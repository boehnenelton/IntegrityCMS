# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Cloudflare Pages Deployment Service.
Resolves Cloudflare API token via inf_secrets (Lib_PY/AI_Core env_vault) and
invokes wrangler pages deploy under active_operation.lock.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.infra.inf_logging import redact_secret
from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver
from src.services.svc_lifecycle import acquire_operation_lock

LOGGER = logging.getLogger(__name__)
_CF_API_BASE = "https://api.cloudflare.com/client/v4"
_CF_PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_CF_ACCOUNT_RE = re.compile(r"^[a-fA-F0-9]{16,64}$")
_REST_BATCH_MAX_FILES = 10
_REST_BATCH_MAX_BYTES = 8_000_000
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


def _cf_api_request(
    method: str,
    api_path: str,
    bearer_token: str,
    payload_bytes: Optional[bytes] = None,
    content_type: Optional[str] = None,
) -> Tuple[int, Any]:
    """Execute a Cloudflare v4 REST API request using stdlib urllib."""
    headers: Dict[str, str] = {"Authorization": f"Bearer {bearer_token}"}
    if content_type:
        headers["Content-Type"] = content_type
    request_obj = urllib.request.Request(
        f"{_CF_API_BASE}{api_path}",
        data=payload_bytes,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request_obj, timeout=60) as response_obj:
            raw_body = response_obj.read().decode("utf-8", errors="replace")
            return response_obj.status, json.loads(raw_body)
    except urllib.error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8", errors="replace")
        return http_err.code, err_body


def _collect_build_manifest(builds_dir: Path) -> Tuple[Dict[str, str], Dict[str, Dict[str, Any]]]:
    """Hash all static build files for Cloudflare Pages Direct Upload."""
    manifest: Dict[str, str] = {}
    asset_map: Dict[str, Dict[str, Any]] = {}
    for entry_path in sorted(builds_dir.rglob("*")):
        if not entry_path.is_file():
            continue
        rel_posix = "/" + entry_path.relative_to(builds_dir).as_posix()
        raw_bytes = entry_path.read_bytes()
        encoded_b64 = base64.b64encode(raw_bytes).decode("ascii")
        ext_clean = entry_path.suffix.lstrip(".").lower()
        blob_key = hashlib.sha256((encoded_b64 + ext_clean).encode("ascii")).hexdigest()[:32]
        guessed_type = mimetypes.guess_type(entry_path.name)[0] or "application/octet-stream"
        if entry_path.name == "_headers":
            guessed_type = "text/plain"
        manifest[rel_posix] = blob_key
        asset_map[blob_key] = {
            "key": blob_key,
            "value": encoded_b64,
            "metadata": {"contentType": guessed_type},
            "base64": True,
        }
    return manifest, asset_map


def _upload_missing_blobs(
    jwt_token: str,
    missing_keys: List[str],
    asset_map: Dict[str, Dict[str, Any]],
) -> Optional[str]:
    """Upload missing base64 blobs to Cloudflare Pages in bounded batches."""
    batch_items: List[Dict[str, Any]] = []
    batch_bytes = 0
    for blob_key in missing_keys:
        item_payload = asset_map[blob_key]
        item_len = len(item_payload["value"])
        if batch_items and (
            len(batch_items) >= _REST_BATCH_MAX_FILES or batch_bytes + item_len > _REST_BATCH_MAX_BYTES
        ):
            status_code, resp_data = _cf_api_request(
                "POST",
                "/pages/assets/upload",
                jwt_token,
                payload_bytes=json.dumps(batch_items).encode("utf-8"),
                content_type="application/json",
            )
            if status_code != 200 or not isinstance(resp_data, dict) or not resp_data.get("success"):
                return f"Cloudflare asset upload failed (HTTP {status_code})."
            batch_items = []
            batch_bytes = 0
        batch_items.append(item_payload)
        batch_bytes += item_len
    if batch_items:
        status_code, resp_data = _cf_api_request(
            "POST",
            "/pages/assets/upload",
            jwt_token,
            payload_bytes=json.dumps(batch_items).encode("utf-8"),
            content_type="application/json",
        )
        if status_code != 200 or not isinstance(resp_data, dict) or not resp_data.get("success"):
            return f"Cloudflare asset upload failed (HTTP {status_code})."
    return None


def _cf_api_ok(status_code: int, resp_data: Any) -> bool:
    """Return True when a Cloudflare v4 API response succeeded."""
    return status_code == 200 and isinstance(resp_data, dict) and bool(resp_data.get("success"))


def _ensure_cf_project_and_jwt(
    account_id: str,
    clean_project: str,
    token: str,
) -> Tuple[Optional[str], Optional[str]]:
    """Ensure the Cloudflare Pages project exists and fetch its Direct Upload JWT."""
    proj_status, proj_resp = _cf_api_request(
        "GET", f"/accounts/{account_id}/pages/projects/{clean_project}", token
    )
    if proj_status == 404:
        create_body = json.dumps({"name": clean_project, "production_branch": "main"}).encode("utf-8")
        proj_status, proj_resp = _cf_api_request(
            "POST",
            f"/accounts/{account_id}/pages/projects",
            token,
            payload_bytes=create_body,
            content_type="application/json",
        )
    if not _cf_api_ok(proj_status, proj_resp):
        return None, f"Cloudflare project lookup/create failed (HTTP {proj_status})."
    tok_status, tok_resp = _cf_api_request(
        "GET", f"/accounts/{account_id}/pages/projects/{clean_project}/upload-token", token
    )
    if not _cf_api_ok(tok_status, tok_resp):
        return None, f"Cloudflare upload-token request failed (HTTP {tok_status})."
    jwt_token = str((tok_resp.get("result") or {}).get("jwt") or "")
    return jwt_token, None


def _deploy_via_rest_api(
    paths: CMSPaths,
    clean_project: str,
    account_id: str,
    token: str,
) -> Dict[str, Any]:
    """Termux/headless fallback: deploy static build via Cloudflare Pages Direct Upload REST API v4."""
    with acquire_operation_lock(paths, operation_name="cloudflare_deploy"):
        try:
            jwt_token, prep_err = _ensure_cf_project_and_jwt(account_id, clean_project, token)
            if prep_err or not jwt_token:
                return {"ok": False, "error": prep_err or "Missing Cloudflare upload JWT."}

            manifest, asset_map = _collect_build_manifest(paths.builds_dir)
            hashes_body = json.dumps({"hashes": list(asset_map.keys())}).encode("utf-8")
            chk_status, chk_resp = _cf_api_request(
                "POST", "/pages/assets/check-missing", jwt_token, hashes_body, "application/json"
            )
            if not _cf_api_ok(chk_status, chk_resp):
                return {"ok": False, "error": f"Cloudflare check-missing failed (HTTP {chk_status})."}
            missing_keys = list(chk_resp.get("result") or [])

            upload_err = _upload_missing_blobs(jwt_token, missing_keys, asset_map)
            if upload_err:
                return {"ok": False, "error": upload_err}

            ups_status, ups_resp = _cf_api_request(
                "POST", "/pages/assets/upsert-hashes", jwt_token, hashes_body, "application/json"
            )
            if not _cf_api_ok(ups_status, ups_resp):
                return {"ok": False, "error": f"Cloudflare upsert-hashes failed (HTTP {ups_status})."}

            boundary = "----CFPagesBoundary" + uuid.uuid4().hex
            multipart_body = b"".join(
                [
                    f'--{boundary}\r\nContent-Disposition: form-data; name="manifest"\r\n\r\n'
                    f"{json.dumps(manifest)}\r\n".encode("utf-8"),
                    f'--{boundary}\r\nContent-Disposition: form-data; name="branch"\r\n\r\nmain\r\n'.encode("utf-8"),
                    f"--{boundary}--\r\n".encode("utf-8"),
                ]
            )
            dep_status, dep_resp = _cf_api_request(
                "POST",
                f"/accounts/{account_id}/pages/projects/{clean_project}/deployments",
                token,
                multipart_body,
                f"multipart/form-data; boundary={boundary}",
            )
            if not _cf_api_ok(dep_status, dep_resp):
                return {"ok": False, "error": f"Cloudflare deployment failed (HTTP {dep_status})."}
            dep_result = dep_resp.get("result") or {}
            LOGGER.info(
                "Cloudflare Pages REST deploy succeeded project=%s deployment_id=%s uploaded=%s",
                clean_project,
                dep_result.get("id"),
                len(missing_keys),
            )
            return {
                "ok": True,
                "method": "rest_api_v4",
                "deployment_id": dep_result.get("id"),
                "url": dep_result.get("url"),
                "files_count": len(manifest),
                "uploaded_blobs": len(missing_keys),
            }
        except (urllib.error.URLError, OSError, ValueError) as exc:
            safe_msg = redact_secret(str(exc), token)
            LOGGER.warning("Cloudflare Pages REST deploy failed project=%s: %s", clean_project, safe_msg)
            return {"ok": False, "error": f"Cloudflare Pages REST deploy error: {safe_msg}"}


def _load_secureenv_cf_vars() -> Dict[str, str]:
    """Read CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN from ~/.env/secure/secureenv_file.sh if present."""
    Found: Dict[str, str] = {}
    Secure_Env_Path = Path.home() / ".env" / "secure" / "secureenv_file.sh"
    if not Secure_Env_Path.is_file():
        return Found
    try:
        for Raw_Line in Secure_Env_Path.read_text(encoding="utf-8", errors="ignore").splitlines():
            Stripped = Raw_Line.strip()
            if not Stripped or Stripped.startswith("#"):
                continue
            if Stripped.startswith("export "):
                Stripped = Stripped[7:].strip()
            if "=" not in Stripped:
                continue
            Key_Part, Val_Part = Stripped.split("=", 1)
            Key_Clean = Key_Part.strip()
            if Key_Clean in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"):
                Found[Key_Clean] = Val_Part.strip().strip("'\"")
    except OSError:
        return Found
    return Found


def _resolve_cloudflare_credentials(token_pointer_ref: str) -> Tuple[str, str]:
    """Resolve Cloudflare API token and account ID from environment pointers or secureenv."""
    secure_vars = _load_secureenv_cf_vars()
    resolver = SecretVaultResolver()
    token = resolver.resolve_pointer(token_pointer_ref) or secure_vars.get("CLOUDFLARE_API_TOKEN", "")
    account_id = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or secure_vars.get("CLOUDFLARE_ACCOUNT_ID", "")).strip()
    return str(token or ""), account_id


def _execute_wrangler_deploy(
    paths: CMSPaths,
    clean_project: str,
    token: str,
    cmd: List[str],
) -> Dict[str, Any]:
    """Run wrangler CLI deployment under the slot operation lock with secret redaction."""
    env = _build_wrangler_env(token)
    with acquire_operation_lock(paths, operation_name="cloudflare_deploy"):
        try:
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False, timeout=600)
        except subprocess.TimeoutExpired:
            LOGGER.warning("Cloudflare Pages deploy timed out after 600s project=%s", clean_project)
            return {"ok": False, "error": "Cloudflare Pages deploy timed out after 600s.", "command": cmd}
        except OSError as exc:
            LOGGER.warning(
                "Cloudflare Pages deploy failed to launch wrangler project=%s: %s",
                clean_project,
                exc,
            )
            return {"ok": False, "error": "Failed to execute wrangler CLI.", "command": cmd}
        safe_stdout = redact_secret(proc.stdout, token)
        safe_stderr = redact_secret(proc.stderr, token)
        if proc.returncode != 0:
            LOGGER.warning(
                "Cloudflare Pages deploy failed project=%s rc=%s stderr=%s",
                clean_project,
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


def deploy_to_cloudflare_pages(
    paths: CMSPaths,
    project_name: str,
    token_pointer_ref: str = "ENV:CLOUDFLARE_API_TOKEN",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Deploy storage/builds/ to Cloudflare Pages using native REST API v4 on Termux or wrangler CLI."""
    clean_project = (project_name or "").strip()
    if not clean_project:
        return {"ok": False, "error": "Cloudflare project name is required."}
    if not _CF_PROJECT_RE.match(clean_project):
        return {"ok": False, "error": f"Invalid Cloudflare project name: {clean_project!r}"}
    if not paths.builds_dir.exists() or not (paths.builds_dir / "index.html").exists():
        return {"ok": False, "error": "No static build found in storage/builds/. Run build first."}

    token, account_id = _resolve_cloudflare_credentials(token_pointer_ref)
    if not token and not dry_run:
        return {"ok": False, "error": f"Could not resolve Cloudflare token from '{token_pointer_ref}' or secureenv."}

    has_valid_account = bool(account_id and _CF_ACCOUNT_RE.match(account_id))
    is_termux_env = bool(os.environ.get("TERMUX_VERSION")) or "com.termux" in str(Path.home())
    wrangler_path = shutil.which("wrangler")
    use_rest_api = is_termux_env or (wrangler_path is None)

    cmd = ["wrangler", "pages", "deploy", str(paths.builds_dir), "--project-name", clean_project]
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "method": "rest_api_v4" if use_rest_api else "wrangler",
            "command": cmd,
            "token_resolved": bool(token),
            "account_resolved": has_valid_account,
        }

    if use_rest_api:
        if has_valid_account:
            return _deploy_via_rest_api(paths, clean_project, account_id, token)
        err_msg = (
            "CLOUDFLARE_ACCOUNT_ID not found for Direct Upload REST API v4."
            if is_termux_env
            else "wrangler CLI not found and CLOUDFLARE_ACCOUNT_ID not configured for Direct Upload REST API v4."
        )
        return {"ok": False, "error": err_msg, "command": cmd}

    return _execute_wrangler_deploy(paths, clean_project, token, cmd)

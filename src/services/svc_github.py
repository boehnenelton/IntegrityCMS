# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: GitHub Repository Stats Sync & ProjectShowcase Import (Hardened).
Validates GitHub hostnames, owner/repo segments, and usernames against strict regexes
before constructing outbound GitHub API requests.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver
from src.domain.dom_projects import merge_github_stats_into_meta, parse_project_meta
from src.domain.dom_security import sanitize_slug, sanitize_url
from src.services.svc_entity_crud import EntityCRUDService
from src.infra.inf_schema_fields import FIELDS

LOGGER = logging.getLogger(__name__)
_GH_USER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_GH_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_GH_API_HOST = "api.github.com"
_GH_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_GH_MAX_TEXT_CHARS = 300
_GH_MAX_RETRIES = 3
_GH_RETRYABLE_STATUSES = frozenset({429, 502, 503, 504})
_GH_MAX_RETRY_AFTER_SECS = 5.0


def _retry_delay_seconds(exc: Exception, attempt: int) -> float:
    """Perform retry delay seconds."""
    if isinstance(exc, urllib.error.HTTPError) and exc.headers:
        retry_hdr = exc.headers.get("Retry-After")
        if retry_hdr:
            try:
                return max(0.0, min(float(retry_hdr), _GH_MAX_RETRY_AFTER_SECS))
            except ValueError:
                LOGGER.debug("Ignoring non-numeric GitHub Retry-After header.")
    return min(0.5 * (2 ** attempt), _GH_MAX_RETRY_AFTER_SECS)


def _sanitize_github_error(exc: Exception) -> str:
    """Sanitize github error."""
    if isinstance(exc, urllib.error.HTTPError):
        return f"GitHub API request failed (HTTP {exc.code})."
    if isinstance(exc, TimeoutError):
        return "GitHub API request failed (timed out)."
    if isinstance(exc, json.JSONDecodeError):
        return "GitHub API request failed (invalid JSON response)."
    return "GitHub API request failed. Check server logs for details." 


class _GitHubOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects that leave https://api.github.com so the Authorization bearer is never replayed elsewhere."""

    def redirect_request(  # type: ignore[override]
        self, req: Any, response_stream: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        """Perform redirect request on _GitHubOnlyRedirectHandler."""
        target = urlparse(newurl)
        if target.scheme.lower() != "https" or (target.hostname or "").lower() != _GH_API_HOST:
            raise urllib.error.HTTPError(newurl, code, "Cross-host redirect refused", headers, response_stream)
        return super().redirect_request(req, response_stream, code, msg, headers, newurl)


def _clip_text(value: Any) -> str:
    """Perform clip text."""
    return str(value or "").strip()[:_GH_MAX_TEXT_CHARS]


def _parse_github_owner_repo(gh_url: str) -> Optional[str]:
    """Parse github owner repo."""
    parsed = urlparse((gh_url or "").strip())
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() not in ("github.com", "www.github.com"):
        return None
    parts = [segment for segment in parsed.path.strip("/").split("/") if segment]
    if len(parts) < 2:
        return None
    owner, repo = parts[0], parts[1].removesuffix(".git")
    if not _GH_USER_RE.match(owner) or not _GH_REPO_RE.match(repo):
        return None
    if owner in (".", "..") or repo in (".", ".."):
        return None
    return f"{owner}/{repo}"


class GitHubPortfolioService:
    """Fetches GitHub repository metadata and syncs/imports into ProjectShowcase."""

    def __init__(self, paths: CMSPaths) -> None:
        """Initialize GitHubPortfolioService."""
        self.paths = paths
        self.crud = EntityCRUDService(paths)
        self.secrets = SecretVaultResolver()

    def _api_get(self, url: str) -> Any:
        """Perform api get on GitHubPortfolioService."""
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "IntegrityCMS"}
        token = self.secrets.resolve_pointer("ENV:GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        opener = urllib.request.build_opener(_GitHubOnlyRedirectHandler())
        raw_body = b""
        for attempt in range(_GH_MAX_RETRIES):
            req = urllib.request.Request(url, headers=headers)
            try:
                with opener.open(req, timeout=10) as resp:
                    raw_body = resp.read(_GH_MAX_RESPONSE_BYTES + 1)
                break
            except urllib.error.HTTPError as exc:
                if exc.code not in _GH_RETRYABLE_STATUSES or attempt + 1 >= _GH_MAX_RETRIES:
                    raise
                time.sleep(_retry_delay_seconds(exc, attempt))
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt + 1 >= _GH_MAX_RETRIES:
                    raise
                time.sleep(_retry_delay_seconds(exc, attempt))
        if len(raw_body) > _GH_MAX_RESPONSE_BYTES:
            raise OSError("GitHub API response exceeded the size cap.")
        return json.loads(raw_body.decode("utf-8"))

    def sync_project_stats(self, project_uuid: str, fetcher: Optional[Any] = None) -> Dict[str, Any]:
        """Sync stars/forks/language from GitHub into project_spec_meta_json."""
        proj = self.crud.get_record("ProjectShowcase", project_uuid)
        if not proj:
            return {"ok": False, "error": "ProjectShowcase not found"}
        proj_meta = parse_project_meta(proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
        repo_candidate = (
            proj.get(FIELDS.PROJECT_GITHUB_URL)
            or (proj_meta.get("bindings") or {}).get("project_repo") or ""
        )
        owner_repo = _parse_github_owner_repo(repo_candidate)
        if not owner_repo:
            return {"ok": False, "error": "Invalid GitHub repository URL"}
        api_url = f"https://api.github.com/repos/{owner_repo}"
        try:
            data = (fetcher or self._api_get)(api_url)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            LOGGER.warning("GitHub API request failed url=%s: %s", api_url, exc)
            return {"ok": False, "error": _sanitize_github_error(exc)}
        if not isinstance(data, dict):
            return {"ok": False, "error": "Unexpected GitHub API response shape."}
        license_info = data.get("license")
        license_name = (
            _clip_text(license_info.get("spdx_id") or license_info.get("name"))
            if isinstance(license_info, dict) else ""
        )
        topics_raw = data.get("topics")
        topics_csv = (
            ", ".join(_clip_text(tok) for tok in topics_raw[:6]
            if str(tok).strip()) if isinstance(topics_raw, list) else ""
        )
        meta = {
            "stars": data.get("stargazers_count", 0),
            "forks": data.get("forks_count", 0),
            "language": _clip_text(data.get("language")),
            "open_issues": data.get("open_issues_count", 0),
            "default_branch": _clip_text(data.get("default_branch")),
            "license": license_name,
            "description": _clip_text(data.get(FIELDS.DESCRIPTION)),
            "pushed_at": _clip_text(data.get("pushed_at"))[:10],
            "topics": topics_csv,
        }
        with self.crud.db.write_lock():
            latest_proj = self.crud.get_record("ProjectShowcase", project_uuid)
            if not latest_proj:
                return {"ok": False, "error": "ProjectShowcase not found"}
            merged_meta = merge_github_stats_into_meta(latest_proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "", meta)
            self.crud.update_record("ProjectShowcase", project_uuid, {"project_spec_meta_json": merged_meta})
        return {"ok": True, "project_uuid": project_uuid, "meta": meta}

    def import_user_repos(
        self,
        username: str,
        category_uuid: Optional[str] = None,
        fetcher: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Import public repositories for a validated GitHub username into ProjectShowcase."""
        clean_user = (username or "").strip()
        if not _GH_USER_RE.match(clean_user):
            return {"ok": False, "error": f"Invalid GitHub username: {username!r}"}
        api_url = f"https://api.github.com/users/{clean_user}/repos?per_page=50&sort=updated"
        try:
            repos: List[Dict[str, Any]] = (fetcher or self._api_get)(api_url)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            LOGGER.warning("GitHub API request failed url=%s: %s", api_url, exc)
            return {"ok": False, "error": _sanitize_github_error(exc)}
        if not isinstance(repos, list):
            return {"ok": False, "error": "Unexpected GitHub API response shape."}
        clean_cat_fk = (category_uuid or "").strip() or None
        if clean_cat_fk and not self.crud.get_record("Category", clean_cat_fk):
            return {"ok": False, "error": "Selected category does not exist."}
        imported: List[str] = []
        with self.crud.db.write_lock():
            existing_slugs = (
                {
                    project_record.get(FIELDS.PROJECT_SLUG)
                    for project_record in self.crud.list_records("ProjectShowcase")
                }
            )
            for repo in repos:
                if not isinstance(repo, dict):
                    continue
                slug = sanitize_slug(repo.get("name", ""))
                if slug in existing_slugs:
                    continue
                canonical_meta = merge_github_stats_into_meta(
                    "",
                    {
                        "stars": repo.get("stargazers_count", 0),
                        "forks": repo.get("forks_count", 0),
                        "language": _clip_text(repo.get("language")),
                        "open_issues": repo.get("open_issues_count", 0),
                    },
                )
                self.crud.create_record(
                    "ProjectShowcase",
                    {
                        "project_slug": slug,
                        "project_title": _clip_text(repo.get("name")) or slug,
                        "project_sub": _clip_text(repo.get(FIELDS.DESCRIPTION)),
                        "project_era": "105",
                        "project_tech_stack": _clip_text(repo.get("language")),
                        "project_cat_uuid_fk": clean_cat_fk,
                        "project_featured_asset_fk": None,
                        "project_github_url": sanitize_url(repo.get("html_url"), allow_relative=False, default=""),
                        "project_demo_url": sanitize_url(repo.get("homepage"), allow_relative=False, default=""),
                        "project_spec_meta_json": canonical_meta,
                    },
                )
                imported.append(slug)
                existing_slugs.add(slug)
        return {"ok": True, "imported_count": len(imported), "imported_slugs": imported}

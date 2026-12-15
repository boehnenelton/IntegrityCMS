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
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver
from src.domain.dom_security import sanitize_slug
from src.services.svc_entity_crud import EntityCRUDService

LOGGER = logging.getLogger(__name__)
_GH_USER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_GH_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


def _parse_github_owner_repo(gh_url: str) -> Optional[str]:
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
        self.paths = paths
        self.crud = EntityCRUDService(paths)
        self.secrets = SecretVaultResolver()

    def _api_get(self, url: str) -> Any:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "IntegrityCMS"}
        token = self.secrets.resolve_pointer("ENV:GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def sync_project_stats(self, project_uuid: str, fetcher: Optional[Any] = None) -> Dict[str, Any]:
        """Sync stars/forks/language from GitHub into project_spec_meta_json."""
        proj = self.crud.get_record("ProjectShowcase", project_uuid)
        if not proj:
            return {"ok": False, "error": "ProjectShowcase not found"}
        owner_repo = _parse_github_owner_repo(proj.get("project_github_url") or "")
        if not owner_repo:
            return {"ok": False, "error": "Invalid GitHub repository URL"}
        api_url = f"https://api.github.com/repos/{owner_repo}"
        try:
            data = (fetcher or self._api_get)(api_url)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            LOGGER.warning("GitHub API request failed url=%s: %s", api_url, exc)
            return {"ok": False, "error": f"GitHub API request failed: {exc}"}
        meta = {
            "stars": data.get("stargazers_count", 0),
            "forks": data.get("forks_count", 0),
            "language": data.get("language") or "",
            "open_issues": data.get("open_issues_count", 0),
        }
        self.crud.update_record("ProjectShowcase", project_uuid, {"project_spec_meta_json": json.dumps(meta)})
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
            return {"ok": False, "error": f"GitHub API request failed: {exc}"}
        existing_slugs = {project_record.get("project_slug") for project_record in self.crud.list_records("ProjectShowcase")}
        imported: List[str] = []
        for repo in repos:
            slug = sanitize_slug(repo.get("name", ""))
            if slug in existing_slugs:
                continue
            self.crud.create_record(
                "ProjectShowcase",
                {
                    "project_slug": slug,
                    "project_title": repo.get("name") or slug,
                    "project_sub": repo.get("description") or "",
                    "project_era": "105",
                    "project_tech_stack": repo.get("language") or "",
                    "project_cat_uuid_fk": category_uuid,
                    "project_featured_asset_fk": None,
                    "project_github_url": repo.get("html_url") or "",
                    "project_demo_url": repo.get("homepage") or "",
                    "project_spec_meta_json": json.dumps(
                        {"stars": repo.get("stargazers_count", 0), "forks": repo.get("forks_count", 0)}
                    ),
                },
            )
            imported.append(slug)
            existing_slugs.add(slug)
        return {"ok": True, "imported_count": len(imported), "imported_slugs": imported}

# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Static Build Internal Link & Anchor Reference Checker.
Audits emitted HTML files in a static build directory for dead internal href/src
references, directory index misses, build-root path escapes, and missing #anchor IDs.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple
from urllib.parse import unquote, urlsplit

_SKIP_SCHEMES = ("http", "https", "mailto", "tel", "data", "javascript", "blob", "ftp", "about")
_HREF_TAGS = frozenset({"a", "link", "area"})
_SRC_TAGS = frozenset({"img", "script", "source", "iframe", "audio", "video", "embed"})


class _HtmlLinkAndIdParser(HTMLParser):
    """Collects element IDs, named anchors, and internal href/src references from HTML."""

    def __init__(self) -> None:
        """Initialize _HtmlLinkAndIdParser."""
        super().__init__(convert_charrefs=True)
        self.element_ids: Set[str] = set()
        self.references: List[Tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, str | None]]) -> None:
        """Handle starttag."""
        lower_tag = tag.lower()
        for attr_name, attr_val in attrs:
            if not attr_val:
                continue
            lower_attr = attr_name.lower()
            value = attr_val.strip()
            if not value:
                continue
            if lower_attr == "id" or (lower_tag == "a" and lower_attr == "name"):
                self.element_ids.add(value)
            elif lower_attr == "href" and lower_tag in _HREF_TAGS:
                self.references.append(("href", value))
            elif lower_attr == "src" and lower_tag in _SRC_TAGS:
                self.references.append(("src", value))


def _is_external_or_ignored_ref(raw_ref: str) -> bool:
    """Return whether external or ignored ref."""
    if not raw_ref or raw_ref.startswith("//"):
        return True
    parsed = urlsplit(raw_ref)
    if parsed.scheme and parsed.scheme.lower() in _SKIP_SCHEMES:
        return True
    if parsed.scheme:
        return True
    return False


def _collect_html_files(build_root: Path) -> List[Path]:
    """Collect html files."""
    html_files: List[Path] = []
    for candidate in sorted(build_root.rglob("*.html")):
        if candidate.is_symlink() or not candidate.is_file():
            continue
        rel_parts = candidate.relative_to(build_root).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        if rel_parts and rel_parts[0] == "standalone_apps":
            continue
        html_files.append(candidate)
    return html_files


def _parse_html_index(
    build_root: Path,
    html_files: List[Path],
) -> Tuple[Dict[str, Set[str]], Dict[str, List[Tuple[str, str]]]]:
    """Parse html index."""
    ids_by_rel: Dict[str, Set[str]] = {}
    refs_by_rel: Dict[str, List[Tuple[str, str]]] = {}
    for html_path in html_files:
        rel_posix = html_path.relative_to(build_root).as_posix()
        parser = _HtmlLinkAndIdParser()
        parser.feed(html_path.read_text(encoding="utf-8", errors="replace"))
        parser.close()
        ids_by_rel[rel_posix] = parser.element_ids
        refs_by_rel[rel_posix] = parser.references
    return ids_by_rel, refs_by_rel


def _resolve_target_file(
    build_root_resolved: Path,
    source_file: Path,
    path_part: str,
) -> Tuple[Path | None, str]:
    """Resolve target file."""
    decoded_path = unquote(path_part)
    if decoded_path.startswith("/"):
        candidate = (build_root_resolved / decoded_path.lstrip("/")).resolve()
    else:
        candidate = (source_file.parent / decoded_path).resolve()

    if not candidate.is_relative_to(build_root_resolved):
        return None, "outside_build_root"

    if candidate.is_dir():
        index_file = (candidate / "index.html").resolve()
        if index_file.is_file() and not index_file.is_symlink() and index_file.is_relative_to(build_root_resolved):
            return index_file, ""
        return None, "missing_directory_index"

    if candidate.is_file() and not candidate.is_symlink():
        return candidate, ""

    return None, "missing_file"


def _validate_single_reference(
    build_root_resolved: Path,
    source_file: Path,
    source_rel: str,
    attr_name: str,
    raw_ref: str,
    ids_by_rel: Dict[str, Set[str]],
) -> Dict[str, str] | None:
    """Validate single reference."""
    parsed = urlsplit(raw_ref)
    path_part = parsed.path
    fragment = unquote(parsed.fragment)

    if not path_part:
        if fragment and fragment not in ids_by_rel.get(source_rel, set()):
            return {
                "source": source_rel,
                "target": raw_ref,
                "attr": attr_name,
                "reason": "missing_anchor",
            }
        return None

    target_file, error_reason = _resolve_target_file(build_root_resolved, source_file, path_part)
    if error_reason or target_file is None:
        return {
            "source": source_rel,
            "target": raw_ref,
            "attr": attr_name,
            "reason": error_reason or "missing_file",
        }

    if fragment and target_file.suffix.lower() == ".html":
        target_rel = target_file.relative_to(build_root_resolved).as_posix()
        if target_rel in ids_by_rel and fragment not in ids_by_rel[target_rel]:
            return {
                "source": source_rel,
                "target": raw_ref,
                "attr": attr_name,
                "reason": "missing_anchor",
            }
    return None


def check_build_internal_links(build_dir: Path) -> Dict[str, Any]:
    """Scan all emitted HTML files in build_dir for broken internal links and anchors."""
    if not build_dir.exists() or not build_dir.is_dir():
        return {
            "ok": False,
            "error": f"Build directory does not exist: {build_dir}",
            "files_scanned": 0,
            "links_checked": 0,
            "broken_count": 0,
            "broken_links": [],
        }

    build_root_resolved = build_dir.resolve()
    html_files = _collect_html_files(build_root_resolved)
    ids_by_rel, refs_by_rel = _parse_html_index(build_root_resolved, html_files)

    links_checked = 0
    broken_links: List[Dict[str, str]] = []
    for html_path in html_files:
        source_rel = html_path.relative_to(build_root_resolved).as_posix()
        for attr_name, raw_ref in refs_by_rel.get(source_rel, []):
            if _is_external_or_ignored_ref(raw_ref):
                continue
            links_checked += 1
            failure = _validate_single_reference(
                build_root_resolved,
                html_path,
                source_rel,
                attr_name,
                raw_ref,
                ids_by_rel,
            )
            if failure is not None:
                broken_links.append(failure)

    return {
        "ok": len(broken_links) == 0,
        "files_scanned": len(html_files),
        "links_checked": links_checked,
        "broken_count": len(broken_links),
        "broken_links": broken_links,
    }

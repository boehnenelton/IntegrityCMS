# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Strict Token Replacement & Unreplaced Token Linter.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import re
from typing import Dict, List

TOKEN_PATTERN = re.compile(r"\{\{\s*([A-Z0-9_]+)\s*\}\}")


def extract_tokens(template_html: str) -> List[str]:
    """Return sorted unique token names present in template_html."""
    return sorted(set(TOKEN_PATTERN.findall(template_html)))


def find_unreplaced_tokens(rendered_html: str) -> List[str]:
    """Return any leftover {{ TOKEN }} strings after rendering."""
    return sorted(set(TOKEN_PATTERN.findall(rendered_html)))


def render_template(template_html: str, context: Dict[str, str], strict: bool = True) -> str:
    """Substitute {{ TOKEN }} slots from context. Raises ValueError on missing tokens when strict=True."""

    def _replace(match: re.Match[str]) -> str:
        """Perform replace."""
        key = match.group(1)
        if key in context:
            val = context[key]
            return "" if val is None else str(val)
        return match.group(0)

    rendered = TOKEN_PATTERN.sub(_replace, template_html)
    if strict:
        leftovers = find_unreplaced_tokens(rendered)
        if leftovers:
            raise ValueError(f"Unreplaced template tokens detected: {leftovers}")
    return rendered

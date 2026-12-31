#!/usr/bin/env python3
"""
Scaffold Fluff & Zero-Filler Linter
Audits template code files (HTML, BEHTML, JSON) for compliance with Zero Filler Content,
Strictly Functional Placeholders, and Invisible Architecture rules.

Version:        1.0.0
Release_Version: 320
RELATIONAL_ID:  96d65353-f1b5-427d-95db-14c2fe0502c4
Author:         Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
"""

import sys
import re
from pathlib import Path

BANNED_FILLER_PATTERNS = [
    r"\blorem\b",
    r"\bipsum\b",
    r"\bdolor\s+sit\b",
    r"\bconsectetur\b",
    r"\bsample\s+text\b",
    r"\bdummy\s+text\b",
    r"\bplaceholder\s+text\b",
    r"\bwelcome\s+to\b",
    r"\bour\s+services\b",
    r"\btestimonials?\b",
]

BANNED_FRAMEWORK_PATTERNS = [
    r"grid\s+space\s+activated",
    r"framework\s+loaded",
    r"lane\s+\d+\s+to\s+\d+\s+active",
    r"container\s+wrapper\s+rendered",
    r"breakpoint\s+triggered",
]

BANNED_IMAGE_HOSTS = [
    r"via\.placeholder\.com",
    r"placeholder\.com",
    r"picsum\.photos",
    r"unsplash\.com",
]


CODE_READ_ERROR = "FLUFF_READ_ERROR"
CODE_BANNED_FILLER = "FLUFF_BANNED_FILLER"
CODE_FRAMEWORK_COMMENTARY = "FLUFF_FRAMEWORK_COMMENTARY"
CODE_BANNED_IMAGE_HOST = "FLUFF_BANNED_IMAGE_HOST"
CODE_VERBOSE_TEXT = "FLUFF_VERBOSE_TEXT"


def audit_template_coded(file_path: Path) -> list:
    """Audit a template file and return (code, message) tuples."""
    coded = []
    try:
        content = file_path.read_text(encoding="utf-8", errors="ignore")
    except Exception as exc:
        return [(CODE_READ_ERROR, f"Unable to read {file_path.name} ({type(exc).__name__})")]

    for pattern in BANNED_FILLER_PATTERNS:
        matches = re.findall(pattern, content, re.IGNORECASE)
        if matches:
            coded.append((CODE_BANNED_FILLER, f"Found forbidden filler pattern: '{matches[0]}'"))

    for pattern in BANNED_FRAMEWORK_PATTERNS:
        matches = re.findall(pattern, content, re.IGNORECASE)
        if matches:
            coded.append((CODE_FRAMEWORK_COMMENTARY, f"Found visible framework commentary: '{matches[0]}'"))

    for pattern in BANNED_IMAGE_HOSTS:
        matches = re.findall(pattern, content, re.IGNORECASE)
        if matches:
            coded.append((CODE_BANNED_IMAGE_HOST, f"Found forbidden placeholder image source: '{matches[0]}'"))

    body_content = re.sub(r"<style[^>]*>.*?</style>", "", content, flags=re.DOTALL | re.IGNORECASE)
    body_content = re.sub(r"<script[^>]*>.*?</script>", "", body_content, flags=re.DOTALL | re.IGNORECASE)
    body_content = re.sub(r"<section id=[\"']about[\"'][^>]*>.*?</section>", "", body_content, flags=re.DOTALL | re.IGNORECASE)
    for block in re.findall(r">([^<]+)<", body_content):
        clean = block.strip()
        if not clean or clean.startswith("{") or clean.startswith("/*") or clean.startswith("var "):
            continue
        if len(clean) > 80 and not clean.startswith("data:"):
            coded.append((CODE_VERBOSE_TEXT, f"Overly verbose placeholder text ({len(clean)} chars): '{clean[:40]}...'"))

    return coded


def audit_template(file_path: Path) -> list:
    """Audit a template file and return human-readable finding strings."""
    return [message for _code, message in audit_template_coded(file_path)]


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 scaffold_fluff_linter.py <template-file-or-dir>")
        sys.exit(1)

    target = Path(sys.argv[1])
    if not target.exists():
        print(f"Path does not exist: {target}", file=sys.stderr)
        sys.exit(1)

    files = [target] if target.is_file() else list(target.glob("**/*.*"))
    target_files = [f for f in files if f.suffix.lower() in (".html", ".htm", ".json", ".bejson", ".txt")]

    total_errors = 0
    print(f"Auditing {len(target_files)} template files under {target.resolve()}...")

    for f in target_files:
        errors = audit_template(f)
        if errors:
            print(f"\nFAIL: {f.name} ({len(errors)} violations):")
            for e in errors:
                print(f"  - {e}")
            total_errors += len(errors)

    if total_errors > 0:
        print(f"\nAudit failed with {total_errors} total filler/framework violations.")
        return 1

    print("\nPASS: All templates conform to Zero Filler Content and Invisible Architecture standards.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

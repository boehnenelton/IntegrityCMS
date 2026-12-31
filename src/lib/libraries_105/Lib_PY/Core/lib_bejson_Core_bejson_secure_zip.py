# @bejson:mod id=bejson_secure_zip deps=bejson_path_guard
"""
Library:         lib_bejson_Core_bejson_secure_zip.py
Family:          Core
Module Purpose:  Zip-slip safe archive entry validator and extractor (4-language H5 parity).
Version:         1.0.0
Release_Version: 350
Date:            2026-12-14
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   346c7de7-030b-4717-92d1-581868cf9540
License:         PolyForm-Noncommercial-1.0.0
Architecture:   BEJSON Integrity Era (105/105a/105SF + Legacy 104/104a, MFDB 1.40/1.31)
"""

from lib_bejson_Core_bejson_path_guard import bejson_path_guard_is_within_root, safe_extract_zip


def secure_zip_validate(entries, target_dir: str) -> bool:
    """Validate a list of archive entry paths (or a ZipFile) against target_dir.
    Raises ValueError on any path traversal, absolute path, null byte, or symlink escape."""
    names = [m.filename for m in entries.infolist()] if hasattr(entries, "infolist") else list(entries)
    for name in names:
        if not name or "\x00" in name or name.startswith("/") or name.startswith("\\") or (len(name) > 1 and name[1] == ":" and name[0].isalpha()):
            raise ValueError(f"[E_ZIP_SLIP] Unsafe archive entry: {name!r}")
        if not bejson_path_guard_is_within_root(name, target_dir):
            raise ValueError(f"[E_ZIP_SLIP] Archive entry escapes target directory: {name!r}")
    return True


__all__ = ["secure_zip_validate", "safe_extract_zip"]
VERSION = "1.0.0"

"""
Tier 1 Library Bridge for IntegrityCMS.
Resolves libraries_105 (vendored under src/lib/libraries_105 or via LIBRARIES_105_PATH)
and registers Lib_PY family paths once for clean imports across the application.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_FAMILIES = (
    "Core",
    "Standards",
    "IntegrityCMS",
    "Taxonomies",
    "Tax_Scaffolds",
    "EBook",
    "Graphics",
    "AI_Core",
)

_BOOTSTRAPPED = False


def resolve_libraries_105_root() -> Path:
    """Locate libraries_105 root without hardcoded host paths."""
    env_override = os.environ.get("LIBRARIES_105_PATH", "").strip()
    if env_override:
        candidate = Path(env_override).expanduser().resolve()
        if (candidate / "Lib_PY" / "Core").is_dir():
            return candidate

    here = Path(__file__).resolve().parent
    candidates = [
        here / "libraries_105",
        here.parents[2] / "libraries_105",
        here.parents[3] / "libraries_105",
    ]
    for candidate in candidates:
        if (candidate / "Lib_PY" / "Core").is_dir():
            return candidate.resolve()

    raise FileNotFoundError(
        "Could not locate libraries_105/Lib_PY/Core. Set LIBRARIES_105_PATH or vendor into src/lib/libraries_105."
    )


def ensure_libraries_105_on_path() -> Path:
    """Idempotently add libraries_105 and its Lib_PY family directories to sys.path."""
    global _BOOTSTRAPPED
    lib_root = resolve_libraries_105_root()
    if _BOOTSTRAPPED:
        return lib_root

    paths_to_add = [str(lib_root)] + [str(lib_root / "Lib_PY" / fam) for fam in _FAMILIES]
    for path_str in reversed(paths_to_add):
        if path_str not in sys.path:
            sys.path.insert(0, path_str)

    _BOOTSTRAPPED = True
    return lib_root


ensure_libraries_105_on_path()

ensure_libraries_105 = ensure_libraries_105_on_path

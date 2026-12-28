"""
V529 / PKG202 Style Consistency Remediation Suite.
Locks in:
- U-09: Canonical 3-tier responsive CSS breakpoint scale (640px, 768px, 1024px)
- U-06: Unified .btn-red / .btn-primary selector and consistent btn-red usage in blueprints
- U-07: Documented neutral surface ramp and breakpoint policy in dev/UIPref.md
- S-06: 100% return type annotation coverage across all application Python functions
- S-04: Unified typing.Dict/List/Set/Tuple generic style (zero mixed dict[/list[/set[/tuple[)
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path
from typing import List, Set


class TestV529StyleConsistency(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parents[1]
    CANONICAL_BREAKPOINTS = frozenset({640, 768, 1024})

    def _app_python_files(self) -> List[Path]:
        files = [self.REPO_ROOT / "cms_cli.py", self.REPO_ROOT / "cms_run.py"]
        for py_path in sorted((self.REPO_ROOT / "src").rglob("*.py")):
            if "libraries_105" in py_path.parts:
                continue
            files.append(py_path)
        return files

    def test_u09_css_media_breakpoints_follow_canonical_three_tier_scale(self) -> None:
        media_px_re = re.compile(r"@media[^{]*?(?:min|max)-width\s*:\s*(\d+)px")
        found_bad: List[str] = []
        found_any: Set[int] = set()
        for css_path in sorted((self.REPO_ROOT / "resources").rglob("*.css")):
            txt = css_path.read_text(encoding="utf-8")
            for match in media_px_re.finditer(txt):
                px_val = int(match.group(1))
                found_any.add(px_val)
                if px_val not in self.CANONICAL_BREAKPOINTS:
                    found_bad.append(f"{css_path.name}:{px_val}px")
        self.assertEqual(found_bad, [], f"Non-canonical CSS breakpoints found: {found_bad}")
        self.assertEqual(found_any, set(self.CANONICAL_BREAKPOINTS))

    def test_u06_button_primary_unified_and_blueprints_use_btn_red(self) -> None:
        admin_css = (self.REPO_ROOT / "resources/scripts/admin-shell.css").read_text(encoding="utf-8")
        self.assertIn(".btn-red,\n.btn-primary {", admin_css)
        self.assertEqual(admin_css.count(".btn-primary {"), 1)
        for bp_path in sorted((self.REPO_ROOT / "src/web/blueprints").glob("*.py")):
            self.assertNotIn("btn-primary", bp_path.read_text(encoding="utf-8"), bp_path.name)

    def test_u07_uipref_documents_palette_ramp_and_breakpoints(self) -> None:
        uipref = (self.REPO_ROOT / "dev/UIPref.md").read_text(encoding="utf-8")
        self.assertIn("## Canonical Palette & Breakpoints", uipref)
        self.assertIn("640px", uipref)
        self.assertIn("768px", uipref)
        self.assertIn("1024px", uipref)

    def test_s06_all_app_functions_have_return_annotations(self) -> None:
        missing: List[str] = []
        for py_path in self._app_python_files():
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns is None:
                    missing.append(f"{py_path.name}:{node.lineno}:{node.name}")
        self.assertEqual(missing, [], f"Functions missing return annotations: {missing}")

    def test_s04_unified_typing_generics_no_mixed_builtin_subscripts(self) -> None:
        builtin_re = re.compile(r"(?<![.\w])(dict|list|set|tuple)\[")
        mixed_hits: List[str] = []
        for py_path in self._app_python_files():
            for lineno, line in enumerate(py_path.read_text(encoding="utf-8").splitlines(), 1):
                if builtin_re.search(line):
                    mixed_hits.append(f"{py_path.name}:{lineno}")
        self.assertEqual(mixed_hits, [], f"Mixed builtin generic annotations found: {mixed_hits}")


if __name__ == "__main__":
    unittest.main()

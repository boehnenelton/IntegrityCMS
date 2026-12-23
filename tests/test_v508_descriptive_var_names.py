"""
V508 / PKG176 Regression Suite:
Self-Describing Variable Naming Gate (Categories A-D).
Enforces:
- Zero cryptic 2-character local/parameter names across src/, cms_run.py, and cms_cli.py
- Zero single-letter-prefixed local/parameter names (e.g. p_build, b_title, d_dir)
- Zero non-index single-letter JS variable declarations in resources/scripts/*.js
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

_ALLOWED_TWO_CHAR_NAMES = frozenset({"db", "ip", "ok", "ad"})
_SINGLE_LETTER_PREFIX_RE = re.compile(r"^[a-z]_[a-z0-9_]+$")
_JS_VAR_DECL_RE = re.compile(r"\b(?:var|let|const)\s+([a-zA-Z_$][a-zA-Z0-9_$]*)\b")


class TestV508DescriptiveVarNames(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parents[1]
        self.py_targets = [
            path
            for path in sorted((self.root / "src").rglob("*.py"))
            if "libraries_105" not in path.parts
        ] + [self.root / "cms_run.py", self.root / "cms_cli.py"]

    def _iter_assigned_names(self, py_file: Path):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for arg in node.args.args + node.args.kwonlyargs + node.args.posonlyargs:
                    if arg.arg not in ("self", "cls"):
                        yield arg.arg, arg.lineno
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                yield node.id, node.lineno
            elif isinstance(node, ast.ExceptHandler) and node.name:
                yield node.name, node.lineno

    def test_zero_cryptic_two_char_python_variables(self) -> None:
        violations: list[str] = []
        for py_file in self.py_targets:
            rel = py_file.relative_to(self.root).as_posix()
            for name, lineno in self._iter_assigned_names(py_file):
                if name == "_" or (name.startswith("__") and name.endswith("__")):
                    continue
                clean = name.lstrip("_")
                if len(clean) == 2 and clean not in _ALLOWED_TWO_CHAR_NAMES:
                    violations.append(f"{rel}:{lineno} ({name})")
        self.assertEqual(violations, [], f"Cryptic 2-char variables detected: {violations}")

    def test_zero_single_letter_prefixed_python_variables(self) -> None:
        violations: list[str] = []
        for py_file in self.py_targets:
            rel = py_file.relative_to(self.root).as_posix()
            for name, lineno in self._iter_assigned_names(py_file):
                if name == "_" or (name.startswith("__") and name.endswith("__")):
                    continue
                clean = name.lstrip("_")
                if _SINGLE_LETTER_PREFIX_RE.match(clean):
                    violations.append(f"{rel}:{lineno} ({name})")
        self.assertEqual(violations, [], f"Single-letter-prefixed variables detected: {violations}")

    def test_zero_non_index_single_letter_js_variables(self) -> None:
        violations: list[str] = []
        for js_file in sorted((self.root / "resources/scripts").glob("*.js")):
            for lineno, line in enumerate(js_file.read_text(encoding="utf-8").splitlines(), 1):
                for match in _JS_VAR_DECL_RE.finditer(line):
                    var_name = match.group(1)
                    if len(var_name) == 1 and var_name not in ("i", "j"):
                        violations.append(f"{js_file.name}:{lineno} ({var_name})")
        self.assertEqual(violations, [], f"Non-index single-letter JS variables detected: {violations}")


if __name__ == "__main__":
    unittest.main()

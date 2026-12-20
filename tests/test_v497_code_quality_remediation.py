"""
V497 / PKG164 Regression Tests:
Audit #04 Code Quality & Static Hygiene Remediations.
"""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_security import format_byte_size
from src.infra.inf_paths import ZIP_SPOOL_MAX_BYTES, write_bytes_atomic

_REPO_ROOT = Path(__file__).resolve().parents[1]
_VERIFIED_REEXPORTS = {
    ("src/infra/inf_db_105.py", "MFDBCoreError"),
    ("src/services/svc_site_builder.py", "TAXONOMY_SKELETONS"),
}


def _prod_python_files() -> list[Path]:
    return [
        path
        for path in sorted((_REPO_ROOT / "src").rglob("*.py"))
        if "libraries_105" not in path.parts and "__pycache__" not in path.parts
    ]


def _cyclomatic_complexity(node: ast.AST) -> int:
    complexity = 1
    for child in ast.walk(node):
        if isinstance(
            child,
            (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.With, ast.AsyncWith, ast.IfExp),
        ):
            complexity += 1
        elif isinstance(child, ast.BoolOp):
            complexity += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            complexity += 1 + len(child.ifs)
    return complexity


class TestV497CodeQualityRemediation(unittest.TestCase):
    """Verify static hygiene invariants, shared helpers, and complexity ceilings."""

    def test_zero_unused_imports_in_production_src(self) -> None:
        unused: list[str] = []
        for path in _prod_python_files():
            rel = path.relative_to(_REPO_ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            imported: dict[str, int] = {}
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported[alias.asname or alias.name.split(".")[0]] = node.lineno
                elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
                    for alias in node.names:
                        if alias.name != "*":
                            imported[alias.asname or alias.name] = node.lineno
            used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
                n.value.id for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
            }
            for sym, lineno in imported.items():
                if sym not in used and (rel, sym) not in _VERIFIED_REEXPORTS:
                    unused.append(f"{rel}:{lineno} ({sym})")
        self.assertEqual(unused, [])

    def test_no_production_function_exceeds_cc_20(self) -> None:
        violations: list[str] = []
        for path in _prod_python_files():
            rel = path.relative_to(_REPO_ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    cc_val = _cyclomatic_complexity(node)
                    if cc_val > 20:
                        violations.append(f"{rel}:{node.lineno} {node.name}() CC={cc_val}")
        self.assertEqual(violations, [])

    def test_zero_public_functions_missing_type_annotations_in_src(self) -> None:
        missing_params: list[str] = []
        missing_returns: list[str] = []
        for path in _prod_python_files():
            rel = path.relative_to(_REPO_ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                    if node.returns is None:
                        missing_returns.append(f"{rel}:{node.lineno} {node.name}()")
                    untyped = [
                        arg.arg
                        for arg in node.args.args + node.args.kwonlyargs
                        if arg.arg not in ("self", "cls") and arg.annotation is None
                    ]
                    if untyped:
                        missing_params.append(f"{rel}:{node.lineno} {node.name}({', '.join(untyped)})")
        self.assertEqual(missing_params, [])
        self.assertEqual(missing_returns, [])

    def test_shared_format_byte_size_and_atomic_write_helpers(self) -> None:
        self.assertEqual(format_byte_size(0), "0 B")
        self.assertEqual(format_byte_size(512), "512 B")
        self.assertEqual(format_byte_size(2048), "2.0 KB")
        self.assertEqual(format_byte_size(3 * 1024 * 1024), "3.0 MB")
        self.assertEqual(ZIP_SPOOL_MAX_BYTES, 8 * 1024 * 1024)

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = Path(tmp_dir) / "sample.bin"
            write_bytes_atomic(dest, b"payload-v497")
            self.assertEqual(dest.read_bytes(), b"payload-v497")
            self.assertEqual(list(Path(tmp_dir).glob("*.part")), [])


if __name__ == "__main__":
    unittest.main()

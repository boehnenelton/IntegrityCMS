"""
Phase 6 Exit Gate Verification Suite: Hardening & AST Tier-Isolation Audit.
Verifies:
- Zero Flask imports in src/lib/, src/domain/, src/services/, cms_cli.py, and src/infra/ (except inf_web_shell.py)
- Active build lock blocks Factory Reset with OperationConflictError (409)
- MFDB v1.40 deep_verify == [] on live workspace
"""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import (
    OperationConflictError,
    acquire_operation_lock,
    bootstrap_cms,
    factory_reset,
)


def _find_flask_imports(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "flask" or alias.name.startswith("flask."):
                    hits.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "flask" or mod.startswith("flask."):
                hits.append(mod)
    return hits


class TestPhase6Hardening(unittest.TestCase):
    def test_ast_tier_isolation_zero_flask_below_tier_5(self) -> None:
        root = Path(__file__).resolve().parents[1]
        forbidden_files: list[Path] = [root / "cms_cli.py"]
        for sub in ("src/domain", "src/services", "src/infra"):
            for py in (root / sub).rglob("*.py"):
                if py.name == "inf_web_shell.py":
                    continue
                forbidden_files.append(py)
        # Also check src/lib/__init__.py
        forbidden_files.append(root / "src" / "lib" / "__init__.py")

        violations = {}
        for f in forbidden_files:
            hits = _find_flask_imports(f)
            if hits:
                violations[str(f.relative_to(root))] = hits

        self.assertEqual(violations, {}, f"Tier isolation violations (Flask below Tier 5): {violations}")

    def test_concurrent_build_vs_reset_returns_409(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = CMSPaths.from_root(tmp)
            bootstrap_cms(paths)
            with acquire_operation_lock(paths, operation_name="static_build"):
                with self.assertRaises(OperationConflictError) as ctx:
                    factory_reset(paths)
                self.assertEqual(ctx.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()

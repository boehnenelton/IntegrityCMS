"""
V507 / PKG175 Regression Suite:
Cohesion Audit & Top-3 Weakest Parts Remediation (COH-01..COH-03).
"""

from __future__ import annotations

import ast
import shutil
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_portfolio_renderer import PortfolioRenderer
from src.infra.inf_paths import CMSPaths
from src.services.svc_documents import compile_ebook_for_slot
from src.services.svc_lifecycle import bootstrap_cms, list_mtv_archetypes


def _cyclomatic(node: ast.AST) -> int:
    score = 1
    for sub in ast.walk(node):
        if isinstance(
            sub,
            (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.With, ast.AsyncWith, ast.IfExp, ast.comprehension),
        ):
            score += 1
        elif isinstance(sub, ast.BoolOp):
            score += len(sub.values) - 1
    return score


class TestV507CohesionRemediation(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parents[1]

    def test_coh01_portfolio_renderer_isolated(self) -> None:
        self.assertTrue(hasattr(PortfolioRenderer, 'render'))
        strat_lines = len((self.root / "src/domain/dom_strategy_renderers.py").read_text(encoding="utf-8").splitlines())
        port_lines = len((self.root / "src/domain/dom_portfolio_renderer.py").read_text(encoding="utf-8").splitlines())
        self.assertLess(strat_lines, 850)
        self.assertGreater(port_lines, 400)

    def test_coh02_zero_private_cross_module_imports(self) -> None:
        targets = [
            path
            for path in sorted((self.root / "src").rglob("*.py"))
            if "libraries_105" not in path.parts
        ] + [self.root / "cms_run.py", self.root / "cms_cli.py"]
        leaks: list[str] = []
        for py_file in targets:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    for alias in node.names:
                        if alias.name.startswith("_") and not alias.name.startswith("__"):
                            leaks.append(f"{py_file.relative_to(self.root)}:{node.lineno} {node.module}.{alias.name}")
        self.assertEqual(leaks, [], f"Private cross-module imports detected: {leaks}")

    def test_coh03_zero_tier5_direct_tier1_imports_and_cc_headroom(self) -> None:
        bypasses: list[str] = []
        for bp_file in sorted((self.root / "src/web/blueprints").glob("*.py")):
            tree = ast.parse(bp_file.read_text(encoding="utf-8"), filename=str(bp_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if node.module == "src.lib" or node.module.startswith("lib_bejson"):
                        bypasses.append(f"{bp_file.name}:{node.lineno} -> {node.module}")
        self.assertEqual(bypasses, [], f"Tier 5 blueprints directly importing Tier 1: {bypasses}")

        for rel_path, fn_name, max_cc in [
            ("src/services/svc_import.py", "batch_import_html_pages", 14),
            ("src/web/blueprints/bp_editorial.py", "_filter_page_records", 12),
        ]:
            tree = ast.parse((self.root / rel_path).read_text(encoding="utf-8"))
            fn_node = next(
                node for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef) and node.name == fn_name
            )
            self.assertLessEqual(_cyclomatic(fn_node), max_cc, f"{rel_path}:{fn_name} CC exceeded {max_cc}")

    def test_coh04_tier4_mtv_catalog_and_ebook_service(self) -> None:
        catalog = list_mtv_archetypes()
        self.assertIsInstance(catalog, list)
        self.assertGreater(len(catalog), 0)

        with tempfile.TemporaryDirectory(prefix="icms_v507_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            shutil.copytree(self.root / "resources", tmp_root / "resources")
            paths = CMSPaths.from_root(tmp_root)
            bootstrap_cms(paths)
            with self.assertRaises(ValueError):
                compile_ebook_for_slot(paths)


if __name__ == "__main__":
    unittest.main()

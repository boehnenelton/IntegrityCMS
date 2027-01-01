"""
AST Code Quality Gate Regression Suite (RF.9).
Enforces:
- 0 unused imports across all application Python files
- 100% CSRF hidden input coverage across all blueprint POST forms
- Max cyclomatic complexity <= 20 across all application functions
- Max nesting depth <= 4 across all application functions
- 0 silent `except Exception: pass/return` swallows
- Deduplicated theme stylesheets (dark.css and light.css <= 20 lines each)
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path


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


def _max_nesting(node: ast.AST, depth: int = 0) -> int:
    best = depth
    for child in ast.iter_child_nodes(node):
        inc = 1 if isinstance(child, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With)) else 0
        best = max(best, _max_nesting(child, depth + inc))
    return best


class TestASTCodeQuality(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parents[1]
        self.app_files = [
            p
            for p in sorted(self.root.rglob("*.py"))
            if "libraries_105" not in p.parts and "tests" not in p.parts and p.read_text(encoding="utf-8").strip()
        ]

    def test_zero_unused_imports(self) -> None:
        unused = []
        for py_file in self.app_files:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            imported = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name != "src.lib":
                            imported[alias.asname or alias.name.split(".")[0]] = node.lineno
                elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
                    for alias in node.names:
                        imported[alias.asname or alias.name] = node.lineno

            used = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    used.add(node.id)
                elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    used.add(node.value.id)
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    # Account for __all__ string re-exports (e.g. MFDBCoreError)
                    used.add(node.value)

            for name, lineno in imported.items():
                if name not in used:
                    unused.append(f"{py_file.relative_to(self.root)}:{lineno} ({name})")
        self.assertEqual(unused, [], f"Unused imports detected: {unused}")

    def test_complexity_and_nesting_ceilings(self) -> None:
        violations = []
        for py_file in self.app_files:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    cc = _cyclomatic(node)
                    nest = _max_nesting(node)
                    if cc > 20 or nest > 4:
                        violations.append(
                            f"{py_file.relative_to(self.root)}:{node.lineno} {node.name}() CC={cc} nesting={nest}"
                        )
        self.assertEqual(violations, [], f"Complexity/nesting ceiling exceeded: {violations}")

    def test_zero_silent_broad_except_swallows(self) -> None:
        swallows = []
        for py_file in self.app_files:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    is_broad = node.type is None or (isinstance(node.type, ast.Name) and node.type.id == "Exception")
                    is_silent = len(node.body) == 1 and isinstance(node.body[0], (ast.Pass, ast.Return))
                    if is_broad and is_silent:
                        swallows.append(f"{py_file.relative_to(self.root)}:{node.lineno}")
        self.assertEqual(swallows, [], f"Silent broad except swallows detected: {swallows}")

    def test_all_blueprint_post_forms_include_csrf_input(self) -> None:
        bp_dir = self.root / "src" / "web" / "blueprints"
        for bp_file in sorted(bp_dir.glob("*.py")):
            if bp_file.name == "__init__.py":
                continue
            src = bp_file.read_text(encoding="utf-8")
            post_forms = len(re.findall(r'method=["\']post["\']', src, re.IGNORECASE))
            csrf_calls = src.count("csrf_input()")
            self.assertEqual(post_forms, csrf_calls, f"CSRF form mismatch in {bp_file.name}: {post_forms} != {csrf_calls}")

    def test_css_theme_files_deduplicated(self) -> None:
        styles = self.root / "resources" / "themes" / "default" / "styles"
        self.assertTrue((styles / "components.css").exists())
        dark_lines = (styles / "dark.css").read_text(encoding="utf-8").splitlines()
        light_lines = (styles / "light.css").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(dark_lines), 20)
        self.assertLessEqual(len(light_lines), 20)

    def test_zero_single_letter_local_variables(self) -> None:
        allowed_single = {"_", "i", "j"}
        violations = []
        for py_file in self.app_files:
            if "lib" in py_file.parts:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    bad = set()
                    all_args = (
                        list(node.args.posonlyargs)
                        + list(node.args.args)
                        + list(node.args.kwonlyargs)
                        + ([node.args.vararg] if node.args.vararg else [])
                        + ([node.args.kwarg] if node.args.kwarg else [])
                    )
                    for arg in all_args:
                        if len(arg.arg) == 1 and arg.arg not in allowed_single:
                            bad.add(arg.arg)
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                            if len(sub.id) == 1 and sub.id not in allowed_single:
                                bad.add(sub.id)
                        elif isinstance(sub, ast.ExceptHandler) and sub.name:
                            if len(sub.name) == 1 and sub.name not in allowed_single:
                                bad.add(sub.name)
                    if bad:
                        violations.append(
                            f"{py_file.relative_to(self.root)}:{node.lineno} {node.name}() -> {sorted(bad)}"
                        )
        self.assertEqual(violations, [], f"Single-letter local variables detected: {violations}")

    def test_all_blueprint_tables_use_render_scroll_table(self) -> None:
        bp_dir = self.root / "src" / "web" / "blueprints"
        raw_tables = []
        for bp_file in sorted(bp_dir.glob("*.py")):
            if bp_file.name == "__init__.py":
                continue
            src = bp_file.read_text(encoding="utf-8")
            if 'class="table-scroll"' in src or "class='table-scroll'" in src:
                raw_tables.append(bp_file.name)
        self.assertEqual(raw_tables, [], f"Raw .table-scroll markup found instead of render_scroll_table(): {raw_tables}")

    def test_zero_inline_styles_sharp_zero_radius_and_no_red_th_borders(self) -> None:
        """Enforce POL_10_6A/POL_05_2A/POL_WHTM_3A across IntegrityCMS blueprints, templates, and stylesheets."""
        inline_style_re = re.compile(r"""\bstyle\s*=\s*["']""", re.IGNORECASE)
        inline_hits = []
        for target_file in sorted(
            list((self.root / "src" / "web" / "blueprints").glob("*.py"))
            + list((self.root / "resources" / "themes" / "default" / "templates").rglob("*.html"))
        ):
            if inline_style_re.search(target_file.read_text(encoding="utf-8")):
                inline_hits.append(str(target_file.relative_to(self.root)))
        self.assertEqual(inline_hits, [], f"Inline style attributes found in blueprints/templates: {inline_hits}")

        radius_re = re.compile(r"border-radius\s*:\s*([^;{}]+)", re.IGNORECASE)
        allowed_radius_re = re.compile(r"^(?:0(?:px|rem|em|%)?(?:\s+!important)?|var\(--radius[^)]*\))$", re.IGNORECASE)
        red_th_re = re.compile(
            r"\bth\b[^{}]*\{[^{}]*border-top\s*:[^;{}]*(?:var\(--accent-red\)|#de2626)",
            re.IGNORECASE | re.DOTALL,
        )
        css_files = sorted(
            list((self.root / "resources" / "themes" / "default" / "styles").rglob("*.css"))
            + [self.root / "resources" / "scripts" / "admin-shell.css"]
        )
        radius_hits = []
        red_th_hits = []
        for css_file in css_files:
            css_text = css_file.read_text(encoding="utf-8")
            rel = str(css_file.relative_to(self.root))
            for match in radius_re.finditer(css_text):
                val = match.group(1).strip()
                if not allowed_radius_re.fullmatch(val):
                    radius_hits.append(f"{rel} ({val})")
            if red_th_re.search(css_text):
                red_th_hits.append(rel)
        self.assertEqual(radius_hits, [], f"Non-zero border-radius found in IntegrityCMS CSS: {radius_hits}")
        self.assertEqual(red_th_hits, [], f"Red border-top on table th found in IntegrityCMS CSS: {red_th_hits}")


if __name__ == "__main__":
    unittest.main()

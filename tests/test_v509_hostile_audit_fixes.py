"""V509 / PKG177 Hostile Audit Hygiene Regression Gate."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestV509HostileAuditFixes(unittest.TestCase):
    def test_no_self_assignment_in_svc_lifecycle(self) -> None:
        source = (ROOT / "src/services/svc_lifecycle.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Name) and isinstance(node.value, ast.Name):
                    self.assertNotEqual(target.id, node.value.id, f"Redundant self-assignment: {target.id}")

    def test_cms_run_no_duplicate_wildcard_stderr_print(self) -> None:
        source = (ROOT / "cms_run.py").read_text(encoding="utf-8")
        self.assertIn("LOGGER.warning(notice)", source)
        self.assertNotIn("print(notice, file=sys.stderr)", source)

    def test_app_error_handlers_omit_duplicate_req_id_slot(self) -> None:
        source = (ROOT / "src/web/app.py").read_text(encoding="utf-8")
        self.assertNotIn("req_id=%s slot=%s", source)

    def test_readme_counts_match_live_codebase(self) -> None:
        from src.web.app import create_app

        app = create_app()
        live_routes = len({rule.rule for rule in app.url_map.iter_rules() if rule.endpoint != "static"})
        live_app_endpoints = len(
            {rule.rule for rule in app.url_map.iter_rules() if rule.endpoint != "static" and "." not in rule.endpoint}
        )
        live_dom_modules = len(list((ROOT / "src/domain").glob("dom_*.py")))

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"{live_dom_modules} dom_*.py modules", readme)
        self.assertIn(f"**{live_routes} routes**", readme)
        self.assertIn(f"{live_app_endpoints} app-level endpoints", readme)


if __name__ == "__main__":
    unittest.main()

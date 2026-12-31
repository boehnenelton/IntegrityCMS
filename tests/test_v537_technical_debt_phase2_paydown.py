"""V537 / PKG210 Regression Suite: Phase 2 Technical Debt Paydown (TD-02, TD-06)."""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_db_105 import DB105Gateway
from tests._test_helpers import stage_bootstrapped_cms_slot
from tests.cms_domain_test_taxonomy_suites import (
    CMS_DOMAIN_TEST_TAXONOMY_REGISTRY,
    list_cms_test_taxonomy_domains,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestV537TechnicalDebtPhase2Paydown(unittest.TestCase):
    """Verify V537 Phase 2 paydown: 100% Flask-free src/infra and domain test taxonomy + golden slot."""

    def test_td06_src_infra_is_100_percent_flask_free_and_web_shell_relocated(self) -> None:
        """inf_web_shell.py is relocated to src/web/web_admin_shell_renderer.py; zero Flask in Tiers 1-4."""
        self.assertFalse((REPO_ROOT / "src" / "infra" / "inf_web_shell.py").exists())
        self.assertTrue((REPO_ROOT / "src" / "web" / "web_admin_shell_renderer.py").is_file())
        for tier_dir in ("infra", "domain", "services"):
            for py_file in (REPO_ROOT / "src" / tier_dir).rglob("*.py"):
                tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            self.assertNotEqual(alias.name.split(".")[0], "flask", f"Flask import in {py_file}")
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        self.assertNotEqual(node.module.split(".")[0], "flask", f"Flask import in {py_file}")

    def test_td02_golden_slot_cache_produces_isolated_verified_slots(self) -> None:
        """stage_bootstrapped_cms_slot returns isolated, deep-verify-clean CMS slots."""
        with tempfile.TemporaryDirectory(prefix="icms_v537_slot_a_") as dir_a, tempfile.TemporaryDirectory(
            prefix="icms_v537_slot_b_"
        ) as dir_b:
            paths_a = stage_bootstrapped_cms_slot(REPO_ROOT, Path(dir_a))
            paths_b = stage_bootstrapped_cms_slot(REPO_ROOT, Path(dir_b))
            self.assertEqual(DB105Gateway(paths_a).deep_verify(), [])
            self.assertEqual(DB105Gateway(paths_b).deep_verify(), [])
            # Verify full mutation isolation between cloned slots
            marker_file = paths_a.storage_dir / "isolation_probe.txt"
            marker_file.write_text("slot-a-only", encoding="utf-8")
            self.assertFalse((paths_b.storage_dir / "isolation_probe.txt").exists())

    def test_td02_domain_test_taxonomy_registry_covers_all_test_modules_uniquely(self) -> None:
        """Every test_*.py module in tests/ must map to exactly one canonical taxonomy domain."""
        live_test_files = sorted(path.name for path in (REPO_ROOT / "tests").glob("test_*.py"))
        mapped_files: list[str] = []
        for domain_name in list_cms_test_taxonomy_domains():
            mapped_files.extend(CMS_DOMAIN_TEST_TAXONOMY_REGISTRY[domain_name])
        self.assertEqual(len(mapped_files), len(set(mapped_files)), "Duplicate test file in taxonomy registry")
        self.assertEqual(sorted(mapped_files), live_test_files)


if __name__ == "__main__":
    unittest.main()

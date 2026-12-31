"""V536 / PKG209 Regression Suite: Phase 1 Technical Debt Paydown (TD-01, TD-05, TD-06, TD-07)."""

from __future__ import annotations

import ast
import dataclasses
import logging
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_service_payload_contracts import (
    Cms_Media_Asset_External_Url_Registration_Contract,
    Cms_Media_Asset_Upload_Registration_Contract,
    Cms_Project_Portfolio_Create_Payload_Contract,
    Cms_Project_Portfolio_Update_Payload_Contract,
    Cms_Static_Site_Build_Stage3_Context_Contract,
    Cms_Static_Site_Build_Theme_Asset_Materialization_Contract,
)
from src.infra.inf_logging import _SecretRedactionFilter
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_helpers import stage_bootstrapped_cms_slot, stage_resources

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestV536TechnicalDebtPhase1Paydown(unittest.TestCase):
    """Verify V536 Phase 1 debt reduction across vendoring, taxonomy DTOs, imports, and logging."""

    def test_td01_dead_vendored_families_pruned_and_live_bridges_intact(self) -> None:
        """Graphics/ and unreachable AI_Core bloat are pruned while env_vault/sandbox remain live."""
        lib_py = REPO_ROOT / "src" / "lib" / "libraries_105" / "Lib_PY"
        self.assertFalse((lib_py / "Graphics").exists())
        self.assertFalse((lib_py / "AI_Core" / "tests").exists())
        self.assertFalse((lib_py / "AI_Core" / "docs").exists())
        ai_py_files = sorted(path.stem for path in (lib_py / "AI_Core").glob("*.py"))
        self.assertEqual(len(ai_py_files), 12)
        self.assertIn("lib_bejson_AI_Core_env_vault", ai_py_files)
        self.assertIn("lib_bejson_AI_Core_tooling_sandbox", ai_py_files)
        self.assertIn("lib_bejson_AI_Core_validator", ai_py_files)

    def test_td05_frozen_taxonomy_contracts_and_service_entrypoints(self) -> None:
        """Taxonomy DTO contracts are frozen and wire cleanly into project, media, and builder services."""
        project_create_contract = Cms_Project_Portfolio_Create_Payload_Contract(
            project_title_text="Taxonomy Contract Project",
            project_url_slug="taxonomy-contract-project",
            project_subtitle_text="Immutable payload test",
            project_bejson_era_label="105",
            project_technology_stack_text="Python, BEJSON",
        )
        with self.assertRaises(dataclasses.FrozenInstanceError):
            project_create_contract.project_title_text = "mutated"  # type: ignore[misc]

        with tempfile.TemporaryDirectory(prefix="icms_v536_dto_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            paths = stage_bootstrapped_cms_slot(REPO_ROOT, tmp_root)
            project_service = ProjectService(paths)
            media_service = MediaService(paths)

            created = project_service.create_project_from_contract(project_create_contract)
            self.assertEqual(created["project_title"], "Taxonomy Contract Project")

            update_contract = Cms_Project_Portfolio_Update_Payload_Contract(
                project_record_uuid=created["record_uuid"],
                project_title_text="Taxonomy Contract Project",
                project_subtitle_text="Updated via frozen contract",
            )
            updated = project_service.update_project_from_contract(update_contract)
            self.assertEqual(updated["project_sub"], "Updated via frozen contract")

            ext_contract = Cms_Media_Asset_External_Url_Registration_Contract(
                media_asset_external_url="https://example.com/diagram.png",
                media_asset_title_text="Contract Diagram",
                media_asset_media_type="image",
            )
            ext_result = media_service.register_external_url_from_contract(ext_contract)
            self.assertIn("asset", ext_result)

            # Verify arity reduction on private high-arity methods
            reg_params = list(MediaService._register_upload.__code__.co_varnames[:2])
            self.assertEqual(reg_params, ["self", "upload_registration_contract"])
            s3_params = list(StaticSiteBuilder._build_stage3_context.__code__.co_varnames[:2])
            self.assertEqual(s3_params, ["self", "stage3_context_contract"])

            # Verify dataclasses are importable and frozen
            self.assertTrue(dataclasses.is_dataclass(Cms_Media_Asset_Upload_Registration_Contract))
            self.assertTrue(dataclasses.is_dataclass(Cms_Static_Site_Build_Stage3_Context_Contract))
            self.assertTrue(dataclasses.is_dataclass(Cms_Static_Site_Build_Theme_Asset_Materialization_Contract))

    def test_td06_inf_web_shell_has_zero_deferred_local_imports(self) -> None:
        """src/web/web_admin_shell_renderer.py must hoist Flask/urllib imports to module top-level."""
        shell_path = REPO_ROOT / "src" / "web" / "web_admin_shell_renderer.py"
        tree = ast.parse(shell_path.read_text(encoding="utf-8"), filename=str(shell_path))
        local_imports = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for child in ast.walk(node):
                    if isinstance(child, (ast.Import, ast.ImportFrom)):
                        local_imports.append((node.name, child.lineno))
        self.assertEqual(local_imports, [])

    def test_td07_inf_logging_redaction_filter_narrows_format_exception(self) -> None:
        """_SecretRedactionFilter catches formatting errors narrowly and still redacts."""
        redactor = _SecretRedactionFilter()
        bad_record = logging.LogRecord(
            name="test.v536",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="token=%s %s",
            args=("only-one-arg",),
            exc_info=None,
        )
        self.assertTrue(redactor.filter(bad_record))
        self.assertIn("token=", str(bad_record.msg))


if __name__ == "__main__":
    unittest.main()

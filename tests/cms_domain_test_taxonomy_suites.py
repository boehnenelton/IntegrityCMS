"""Canonical Domain-Organized Test Taxonomy Registry & CLI Runner (TD-02).

Maps every IntegrityCMS unittest module into explicit, long-descriptive domain
taxonomy suites so developers can run targeted domain slices without grepping
chronological version-stamped audit filenames.
"""

from __future__ import annotations

import argparse
import sys
import unittest
from typing import Dict, Tuple

CMS_DOMAIN_TEST_TAXONOMY_REGISTRY: Dict[str, Tuple[str, ...]] = {
    "Cms_Browser_End_To_End_Verification_Suite": (
        "test_playwright_e2e.py",
        "test_ui_tables_taxonomies_browser.py",
    ),
    "Cms_Cli_Admin_And_Multisite_Contracts_Suite": (
        "test_phase4_admin_app.py",
        "test_phase5_archetypes_migrate.py",
        "test_step1_integritycms_admin_ui.py",
        "test_step2_multisite_registry.py",
        "test_v470_slot_snapshots.py",
        "test_v473_cli_crud.py",
        "test_v525_cli_admin_parity.py",
    ),
    "Cms_Documentation_And_Ebook_Contracts_Suite": (
        "test_v474_document_taxonomy.py",
        "test_v476_document_optimizations.py",
    ),
    "Cms_Editorial_And_Home_Widgets_Contracts_Suite": (
        "test_v448_media_domains_and_page_creation.py",
        "test_v449_feed_author_pacific_sort.py",
        "test_v452_pages_scoped_categories.py",
        "test_v453_pages_categories_sidebar_and_zip.py",
        "test_v454_home_page_editor_widgets_and_ratelimit.py",
        "test_v455_uncategorized_and_editorial_cards.py",
        "test_v480_bulletins_widget_only_nav.py",
        "test_v481_authors_taxonomy.py",
        "test_v534_author_profiles.py",
        "test_v535_subtab_views_and_authors.py",
        "test_v482_home_custom_html_article.py",
        "test_v485_reusable_widgets_and_post_slot.py",
        "test_v491_project_bulletins_and_github_widget.py",
        "test_v4_advanced_page_category_mgmt.py",
        "test_v518_editorial_quick_modals.py",
        "test_v527_sidebar_home_and_agent_intent.py",
    ),
    "Cms_Governance_Quality_And_Audit_Contracts_Suite": (
        "test_ast_code_quality.py",
        "test_current_state_contract.py",
        "test_v472_batch_html_import.py",
        "test_v508_descriptive_var_names.py",
        "test_v509_hostile_audit_fixes.py",
        "test_v520_audit_harden_optimize.py",
        "test_v523_top3_features.py",
        "test_v524_next3_features.py",
        "test_v533_debug_agents_editor.py",
        "test_v536_blueprint_settings_subtab.py",
        "test_v538_build_publish_and_settings_subtabs.py",
        "test_v536_technical_debt_phase1_paydown.py",
        "test_v537_technical_debt_phase2_paydown.py",
        "test_v538_technical_debt_phase3_paydown.py",
    ),
    "Cms_Infrastructure_And_Reliability_Contracts_Suite": (
        "test_phase1_infra_schema.py",
        "test_v458_logging_and_storage_hygiene.py",
        "test_v486_timestamp_standards.py",
        "test_v506_observability_diagnostics.py",
        "test_v512_wave1_observability.py",
        "test_v531_reliability_observability_audit.py",
    ),
    "Cms_Media_Gallery_And_Video_Contracts_Suite": (
        "test_v445_coverage_remediation.py",
        "test_v447_top3_remediation.py",
        "test_v450_cohesion_design_remediation.py",
        "test_v457_audit_remediation.py",
        "test_v459_wave_abc_remediation.py",
        "test_v460_wave_d_remediation.py",
        "test_v487_external_media_registration.py",
        "test_v492_paths_cohesion_remediation.py",
        "test_v493_audit_remediation.py",
        "test_v494_resource_leak_remediation.py",
        "test_v495_state_machine_remediation.py",
        "test_v496_error_resilience_remediation.py",
        "test_v497_code_quality_remediation.py",
        "test_v501_server_file_picker.py",
        "test_v507_cohesion_remediation.py",
        "test_v510_video_hub.py",
        "test_v511_video_feed_visibility.py",
        "test_v514_image_gallery_imgbb.py",
        "test_v517_full_audit_remediation.py",
        "test_v521_merged_audit_remediation.py",
        "test_v528_audit_remediation.py",
        "test_v530_full_remediation.py",
        "test_v533_baseline_audit_remediation.py",
        "test_v534_full_scope_audit_remediation.py",
    ),
    "Cms_Portfolio_And_Projects_Contracts_Suite": (
        "test_v478_projects_taxonomy.py",
        "test_v488_project_manager_and_media.py",
        "test_v490_project_minisite_subtabs.py",
        "test_v499_projects_integration.py",
    ),
    "Cms_Security_And_Hardening_Contracts_Suite": (
        "test_phase6_hardening.py",
        "test_red_team_remediation.py",
        "test_rta_security_hardening.py",
        "test_v444_hardening_optimization.py",
        "test_v456_red_team_hardening.py",
        "test_v462_red_team_remediation.py",
        "test_v468_audit_hardening.py",
        "test_v475_doc_red_team_remediation.py",
        "test_v477_final_audit_hardening.py",
        "test_v479_projects_redteam_audit.py",
        "test_v483_redteam_top3_hardening.py",
        "test_v489_redteam_integrity_audit.py",
        "test_v500_red_team_remediation.py",
        "test_v504_security_privacy_polish.py",
        "test_v515_gallery_cohesion_redteam.py",
        "test_v542_album_gallery_and_project_carousel.py",
        "test_v522_red_team_remediation.py",
    ),
    "Cms_Static_Builder_And_Theme_Contracts_Suite": (
        "test_phase2_templates_themes.py",
        "test_phase3_builder_cli.py",
        "test_v320_sf_and_becss.py",
        "test_v484_cohesion_design_and_breadcrumbs.py",
        "test_v4_becss_mobile_overhaul.py",
        "test_v526_typography_preset.py",
        "test_v546_light_theme_content_and_table_audit.py",
        "test_v529_style_consistency.py",
    ),
}


def list_cms_test_taxonomy_domains() -> Tuple[str, ...]:
    """Return all canonical domain taxonomy suite names in sorted order."""
    return tuple(sorted(CMS_DOMAIN_TEST_TAXONOMY_REGISTRY.keys()))


def load_cms_domain_test_suite(domain_suite_name: str) -> unittest.TestSuite:
    """Load a unittest.TestSuite containing all modules mapped to ``domain_suite_name``."""
    if domain_suite_name not in CMS_DOMAIN_TEST_TAXONOMY_REGISTRY:
        raise KeyError(f"Unknown test taxonomy domain: {domain_suite_name}")
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for filename in CMS_DOMAIN_TEST_TAXONOMY_REGISTRY[domain_suite_name]:
        module_name = f"tests.{filename[:-3]}"
        suite.addTests(loader.loadTestsFromName(module_name))
    return suite


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for listing or executing domain-scoped IntegrityCMS test suites."""
    parser = argparse.ArgumentParser(description="Run IntegrityCMS tests by domain taxonomy.")
    parser.add_argument("--list", action="store_true", help="List domain taxonomy suites and counts.")
    parser.add_argument("--domain", default="", help="Exact domain taxonomy suite name to execute.")
    args = parser.parse_args(argv)
    if args.list or not args.domain:
        for dom in list_cms_test_taxonomy_domains():
            print(f"{dom}: {len(CMS_DOMAIN_TEST_TAXONOMY_REGISTRY[dom])} modules")
        return 0
    suite = load_cms_domain_test_suite(args.domain)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

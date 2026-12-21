- **Domains**: `[global, document, data_bejson, branding, libraries_105]`
> **Status:** Archived (Historical RF.1-RF.9 Refactor Checklist - Superseded by `dev/change-log.md` and `dev/TODO.md`)

# BEJSON_CMS_105 AST Remediation & Refactor Checklist

**Audit Source:** Ground-Up AST Code Quality & Complexity Audit (2026-12-05)
**Current Status:** COMPLETE (RF.1-RF.9 Verified)
**Active Step:** All Refactor Steps Complete
**Last Updated:** 2026-12-15 (Archived)

---

- [x] **RF.1** Deduplicate `resources/styles/dark.css` and `light.css` (extract shared component CSS into `components.css`, update `dom_theme_engine.py`, leave pure `:root` tokens in `dark.css`/`light.css`)
- [x] **RF.2** Eliminate cross-file utility overlap (`unpack_105_records()` and `get_site_config_map()` in `inf_db_105.py`; shared `generate_thumbnail()` in `svc_media.py` reused by `svc_lifecycle.py`)
- [x] **RF.3** Remove all 7 unused imports, delete discarded `build_index` call, and narrow all silent `except Exception:` blocks to specific exception tuples
- [x] **RF.4** Decompose `StaticSiteBuilder.build()` (391 lines, CC=104) into 8 clean stage methods with clear variable names
- [x] **RF.5** Decompose `migrate_legacy_104_cms()` (222 lines, CC=70) into focused helper functions with clear variable names
- [x] **RF.6** Decompose `StandaloneAppsService.upload_app_bundle()` (max nesting 7 -> <=3) and `dom_strategy_renderers.py` (`_render_sanitized_body` + per-item helpers, CC <= 12)
- [x] **RF.7** Clean up ambiguous variable names (`_f` -> `_field_descriptor`, disambiguate `doc`/`p`/`r`/`a`/`res` across core modules)
- [x] **RF.8** Add `csrf_input()` helper in `inf_web_shell.py`, inject `_csrf_token` into all 31 blueprint `POST` forms, and replace unchecked `request.form["record_uuid"]` indexing in `bp_dashboard.py`
- [x] **RF.9** Add AST quality-gate regression test (`tests/test_ast_code_quality.py`), verify 100% pass across all tests, update `dev/change-log.md`, and package `BEJSON_CMS_105_refactored.zip`

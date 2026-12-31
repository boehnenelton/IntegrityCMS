"""
Library:         lib_bejson_IntegrityCMS_errors.py
Family:          IntegrityCMS
Description:     Canonical error-code registry (680-689) for the CMS 105 library family.
Version:         1.0.0
Release_Version: 350
Date:            2026-11-24
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
RELATIONAL_ID:   60b5348d-b0b5-4f4b-953a-ce13e05891e5
License:         PolyForm-Noncommercial-1.0.0
Module Purpose: Canonical error-code registry (680-689) for the CMS 105 library family.
Architecture:   BEJSON Integrity Era (105/105a/105SF + Legacy 104/104a, MFDB 1.40/1.31)
Format_Creator: Elton Boehnen
"""
from __future__ import annotations
from typing import Dict

VERSION = "1.0.0"

E_CMS_VALIDATION_FAILED = 680  # CMS document or model failed BEJSON schema validation
E_CMS_ROUTE_NOT_FOUND = 681  # Requested CMS route or slug could not be resolved
E_CMS_AUTH_DENIED = 682  # CMS administrative authentication or CSRF check failed
E_CMS_TEMPLATE_ERROR = 683  # CMS template compilation or rendering failed
E_CMS_PUBLISH_FAILED = 684  # CMS static site export or asset sync failed

ERROR_NAMES: Dict[int, str] = {
    680: "E_CMS_VALIDATION_FAILED",
    681: "E_CMS_ROUTE_NOT_FOUND",
    682: "E_CMS_AUTH_DENIED",
    683: "E_CMS_TEMPLATE_ERROR",
    684: "E_CMS_PUBLISH_FAILED",
}

"""
Library:         lib_bejson_Taxonomies_errors.py
Family:          Taxonomies
Description:     Canonical error-code registry (780-784) for the Taxonomies 105 library family.
Version:         1.0.0
Release_Version: 350
Date:            2026-11-24
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
RELATIONAL_ID:   b63a0ea1-8441-4cc0-8a3c-51c097983015
License:         PolyForm-Noncommercial-1.0.0
Module Purpose: Canonical error-code registry (780-784) for the Taxonomies 105 library family.
Architecture:   BEJSON Integrity Era (105/105a/105SF + Legacy 104/104a, MFDB 1.40/1.31)
Format_Creator: Elton Boehnen
"""
from __future__ import annotations
from typing import Dict

VERSION = "1.0.0"

E_TAXONOMIES_DEPRECATED = 780  # Taxonomies family is deprecated; migrate to Standardized_Entities
E_TAXONOMIES_VALIDATION_FAILED = 781  # Taxonomy document failed schema validation

ERROR_NAMES: Dict[int, str] = {
    780: "E_TAXONOMIES_DEPRECATED",
    781: "E_TAXONOMIES_VALIDATION_FAILED",
}

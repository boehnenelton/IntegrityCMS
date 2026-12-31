"""
Library:         lib_bejson_Tax_Scaffolds_errors.py
Family:          Tax_Scaffolds
Description:     Canonical error-code registry (785-789) for the Tax_Scaffolds 105 library family.
Version:         1.0.0
Release_Version: 350
Date:            2026-11-24
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
RELATIONAL_ID:   01943e77-77fd-4820-ba84-d79197a687c4
License:         PolyForm-Noncommercial-1.0.0
Module Purpose: Canonical error-code registry (785-789) for the Tax_Scaffolds 105 library family.
Architecture:   BEJSON Integrity Era (105/105a/105SF + Legacy 104/104a, MFDB 1.40/1.31)
Format_Creator: Elton Boehnen
"""
from __future__ import annotations
from typing import Dict

VERSION = "1.0.0"

E_TAX_SCAFFOLDS_DEPRECATED = 785  # Tax_Scaffolds family is deprecated; migrate to Standardized_Entities
E_TAX_SCAFFOLDS_VALIDATION_FAILED = 786  # Tax_Scaffolds document failed schema validation

ERROR_NAMES: Dict[int, str] = {
    785: "E_TAX_SCAFFOLDS_DEPRECATED",
    786: "E_TAX_SCAFFOLDS_VALIDATION_FAILED",
}

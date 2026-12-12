"""
Library:         __init__.py
Family:          Core
Module Purpose:  Package entry point for the Core family.
Architecture:    Format-level BEJSON layer that works on any BEJSON document (105, 105a, 105SF) through positional Fields/Values and the field-map cache. It does not orchestrate MFDB and is not specific to 104db.
Format_Scope:    105 | 105a | 105SF (Official Core) | 104db DEPRECATED & Nested (Legacy Modules) | MFDB 1.40 | Chunked-105a | mfdb140
Glossary:        BEJSON 105, 105a, and 105SF are the Integrity Era formats (Format_Version). 105SF = ONE file holding 2+ entity types
                 (Record_Type_Parent discriminator, null-padding). MFDB is NOT a format and NOT 104db: it is a layer made of one 104a manifest
                 (105a.mfdb.bejson) plus dense 104 entity files linked by Parent_Hierarchy. mfdb140 = an MFDB packed into one Chunked-105a document.
Version:         3.1.0
Release_Version: 320
Date:            2026-12-06
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   cb62d3d7-8ec3-46c0-8909-8304d7c36525
"""

# This package's public API is exposed by its constituent modules.
# Import directly from the relevant submodule, e.g.:
#   from lib_bejson_Core_... import ...
# Do not import HTML3 modules here — they live in Lib_PY/HTML/.
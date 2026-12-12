# @bejson:mod id=bejson_provider deps=bejson_core
"""
Library:         lib_bejson_Core_bejson_provider.py
Family:          Core
Module Purpose:  Default-schema provider: a 105a paths schema and a single-file 105SF Category/Note index schema, with load/save helpers.
Architecture:    Provides default schemas for BEJSON Pad. The index schema is BEJSON 105SF (Category + Note with FK); the paths schema is BEJSON 105a.
Format_Scope:    105a (paths schema) + 105SF (Note/Category index); NOT MFDB
Version:         3.0.0
Release_Version: 320
Date:            2026-12-09
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   0a35ebbd-8e32-449e-8243-7c33eaf33689
"""

import os
import json
import datetime
from lib_bejson_Core_bejson_core import (
    bejson_core_atomic_write,
    bejson_core_create_105a,
    bejson_core_define_field,
    bejson_core_get_field_map,
)
from lib_bejson_Core_bejson_core import sf_core_create_document, sf_core_define_field


class BEJSONProvider:
    @staticmethod
    def get_paths_schema():
        return bejson_core_create_105a(
            "PathEntry",
            [
                {"name": "path_id", "type": "string"},
                {"name": "path_type", "type": "string"},
                {"name": "path", "type": "string"},
                {"name": "label", "type": "string"},
                {"name": "created_at", "type": "string"},
            ],
            [],
            Schema_Version="1.0.0",
            Application_Name="BEJSON Pad",
        )

    @staticmethod
    def get_index_schema():
        return sf_core_create_document({
            "Category": [
                sf_core_define_field("cat_id", "string"),
                sf_core_define_field("cat_name", "string"),
                sf_core_define_field("created_at_cat", "string"),
            ],
            "Note": [
                sf_core_define_field("note_id", "string"),
                sf_core_define_field("note_name", "string"),
                sf_core_define_field("cat_uuid_fk", "string", fk_target_entity="Category", fk_on_delete="restrict"),
                sf_core_define_field("file_path", "string"),
                sf_core_define_field("created_at_note", "string"),
                sf_core_define_field("updated_at", "string"),
            ],
        })

    @staticmethod
    def load_bejson(path, default_schema):
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                doc = json.load(f)
            if isinstance(doc, dict):
                doc.pop("_bejson_field_map", None)
            return doc
        return default_schema

    @staticmethod
    def save_bejson(path, data):
        bejson_core_atomic_write(path, data)

    @staticmethod
    def get_fields_map(db):
        return bejson_core_get_field_map(db)

    @staticmethod
    def now_iso():
        return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
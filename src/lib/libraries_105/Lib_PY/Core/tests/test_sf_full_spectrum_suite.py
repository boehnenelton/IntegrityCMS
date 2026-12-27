"""
Library:         test_sf_full_spectrum_suite.py
Family:          Core
Module Purpose:  Full-spectrum verification & adversarial stress suite for BEJSON SF
                 (104SF & 105SF): lib_bejson_Core_sf_validator.py and lib_bejson_Core_sf_core.py.
                 Covers header/key contracts, entity identifiers, all 6 canonical types + bool/int
                 traps, document-wide UUID uniqueness, two-level field_map + freshness, CRUD,
                 live FK checks, deep/diamond/self-ref/cycle atomic in-memory cascades, rollback
                 guarantees, atomic disk I/O, validate_bejson dispatch, and 1,000-row scale checks.
Version:         1.0.0
Release_Version: 320
Date:            2026-12-06
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   c15d8a92-1b8c-4e35-ad67-9a2f8c0b3e56
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

_CORE_DIR = Path(__file__).resolve().parent.parent
if str(_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(_CORE_DIR))

from lib_bejson_Core_bejson_errors import (  # noqa: E402
    E_DUPLICATE_FIELD_NAME,
    E_DUPLICATE_FIELD_UUID,
    E_FIELD_INTEGRITY_MISMATCH,
    E_INVALID_FIELDS,
    E_INVALID_FORMAT,
    E_INVALID_FORMAT_CREATOR,
    E_INVALID_JSON,
    E_INVALID_RECORDS_TYPE,
    E_INVALID_VALUES,
    E_INVALID_VERSION,
    E_MFDB_FK_CASCADE_CYCLE,
    E_MFDB_FK_INVALID_ON_DELETE,
    E_MFDB_FK_RESTRICT_VIOLATION,
    E_MFDB_FK_TARGET_ENTITY_UNKNOWN,
    E_MFDB_FK_UNRESOLVED,
    E_RECORD_LENGTH_MISMATCH,
    E_RECORD_NOT_FOUND,
    E_RESERVED_KEY_COLLISION,
    E_SF_DUPLICATE_RECORD_UUID,
    E_SF_ENTITY_KEY_MISMATCH,
    E_SF_INVALID_ENTITY_NAME,
    E_TYPE_MISMATCH,
)
from lib_bejson_Core_bejson_core import bejson_core_get_field_map  # noqa: E402
from lib_bejson_Core_bejson_validator import validate_bejson  # noqa: E402
from lib_bejson_Core_bejson_core import (  # noqa: E402
    SFCascadeCycleError,
    SFCoreError,
    sf_core_add_record,
    sf_core_atomic_write,
    sf_core_create_document,
    sf_core_define_field,
    sf_core_delete_record,
    sf_core_field_map_is_fresh,
    sf_core_get_by_uuid,
    sf_core_get_field_map,
    sf_core_get_records,
    sf_core_load_file,
    sf_core_serialize,
    sf_core_transaction,
    sf_core_update_record,
)
from lib_bejson_Core_bejson_validator import (  # noqa: E402
    sf_validator_check_referential_integrity,
    sf_validator_validate_document,
    sf_validator_validate_file,
    validate_sf_document,
    validate_sf_file,
)


def _sample_105sf() -> dict:
    doc = sf_core_create_document({
        "ENTITY1": [
            sf_core_define_field("s", "string"),
            sf_core_define_field("i", "integer"),
            sf_core_define_field("n", "number"),
            sf_core_define_field("b", "boolean"),
            sf_core_define_field("a", "array"),
            sf_core_define_field("o", "object"),
        ],
        "ENTITY_TEST2": [
            sf_core_define_field("label", "string"),
            sf_core_define_field("count", "integer"),
        ],
    })
    sf_core_add_record(doc, "ENTITY1", {"s": "hello", "i": 42, "n": 3.14, "b": True, "a": [1, 2], "o": {"k": "v"}})
    sf_core_add_record(doc, "ENTITY_TEST2", {"label": "alpha", "count": 7})
    doc.pop("_bejson_field_map", None)
    return doc


def _sample_105sf_org() -> tuple[dict, str, str, str]:
    doc = sf_core_create_document(
        {
            "Departments": [
                sf_core_define_field("name", "string"),
                sf_core_define_field("budget", "number"),
            ],
            "Employees": [
                sf_core_define_field("name", "string"),
                sf_core_define_field("dept_fk", "string", fk_target_entity="Departments", fk_on_delete="cascade"),
                sf_core_define_field("manager_fk", "string", fk_target_entity="Employees", fk_on_delete="null"),
            ],
            "AuditLogs": [
                sf_core_define_field("action", "string"),
                sf_core_define_field("emp_fk", "string", fk_target_entity="Employees", fk_on_delete="null"),
            ],
        },
        format_version="105SF",
    )
    dept_id = sf_core_add_record(doc, "Departments", {"name": "Core", "budget": 125000.5})
    emp_id = sf_core_add_record(doc, "Employees", {"name": "Ada", "dept_fk": dept_id, "manager_fk": None})
    log_id = sf_core_add_record(doc, "AuditLogs", {"action": "HIRE", "emp_fk": emp_id})
    return doc, dept_id, emp_id, log_id


class TestSFHeaderAndStructuralValidation(unittest.TestCase):
    def test_non_dict_roots_rejected(self) -> None:
        for bad in (None, [], "{}", 123, True):
            res = validate_sf_document(bad)
            self.assertFalse(res.valid)
            self.assertIn(E_INVALID_JSON, [e.code for e in res.errors])

    def test_header_fields_enforced(self) -> None:
        base = _sample_105sf()

        d = copy.deepcopy(base)
        d["Format"] = "JSON"
        self.assertIn(E_INVALID_FORMAT, [e.code for e in validate_sf_document(d).errors])

        d = copy.deepcopy(base)
        d["Format_Creator"] = "Someone Else"
        self.assertIn(E_INVALID_FORMAT_CREATOR, [e.code for e in validate_sf_document(d).errors])

        for bad_ver in ("104", "105", "104db", "105db", "106SF", "", None):
            d = copy.deepcopy(base)
            d["Format_Version"] = bad_ver
            self.assertIn(E_INVALID_VERSION, [e.code for e in validate_sf_document(d).errors])

    def test_records_type_and_entity_identifier_rules(self) -> None:
        base = _sample_105sf()

        # Fewer than 2 entities
        for rt in ([], ["ENTITY1"], "ENTITY1", None):
            d = copy.deepcopy(base)
            d["Records_Type"] = rt
            self.assertIn(E_INVALID_RECORDS_TYPE, [e.code for e in validate_sf_document(d).errors])

        # Duplicate entities
        d = copy.deepcopy(base)
        d["Records_Type"] = ["ENTITY1", "ENTITY1"]
        self.assertIn(E_SF_INVALID_ENTITY_NAME, [e.code for e in validate_sf_document(d).errors])

        # Invalid identifier syntax
        for bad_name in ("123Start", "_LeadingUnderscore", "Has Space", "Has-Dash", "Has.Dot", "", 99):
            d = copy.deepcopy(base)
            d["Records_Type"] = [bad_name, "ENTITY_TEST2"]
            res = validate_sf_document(d)
            self.assertFalse(res.valid)
            self.assertIn(E_SF_INVALID_ENTITY_NAME, [e.code for e in res.errors])

    def test_exact_4_plus_2n_key_contract(self) -> None:
        base = _sample_105sf()

        # Missing Fields_<E>
        d = copy.deepcopy(base)
        del d["Fields_ENTITY1"]
        self.assertIn(E_SF_ENTITY_KEY_MISMATCH, [e.code for e in validate_sf_document(d).errors])

        # Missing Values_<E>
        d = copy.deepcopy(base)
        del d["Values_ENTITY_TEST2"]
        self.assertIn(E_SF_ENTITY_KEY_MISMATCH, [e.code for e in validate_sf_document(d).errors])

        # Orphaned extra table / custom header
        for extra_key in ("Fields_Ghost", "Values_Ghost", "Custom_Header", "Fields", "Values"):
            d = copy.deepcopy(base)
            d[extra_key] = []
            res = validate_sf_document(d)
            self.assertFalse(res.valid)
            self.assertIn(E_SF_ENTITY_KEY_MISMATCH, [e.code for e in res.errors])

        # In-memory cache keys allowed in memory, forbidden when persisted=True
        d = copy.deepcopy(base)
        d["_bejson_field_map"] = {}
        self.assertTrue(validate_sf_document(d, persisted=False).valid)
        self.assertFalse(validate_sf_document(d, persisted=True).valid)

    def test_field_definition_and_type_matrix(self) -> None:
        doc = _sample_105sf()
        self.assertTrue(validate_sf_document(doc).valid)
        self.assertTrue(validate_bejson(doc).valid)

        # Empty or non-list Fields
        for bad_fields in ([], "not-a-list", [123]):
            d = copy.deepcopy(doc)
            d["Fields_ENTITY1"] = bad_fields
            self.assertTrue(any(c in (E_INVALID_FIELDS, E_DUPLICATE_FIELD_NAME) for c in [e.code for e in validate_sf_document(d).errors]))

        # Reserved '_' field name
        d = copy.deepcopy(doc)
        d["Fields_ENTITY1"][0]["name"] = "_hidden"
        self.assertIn(E_RESERVED_KEY_COLLISION, [e.code for e in validate_sf_document(d).errors])

        # Duplicate field name inside same entity
        d = copy.deepcopy(doc)
        d["Fields_ENTITY1"][1]["name"] = "s"
        self.assertTrue(any(c in (E_INVALID_FIELDS, E_DUPLICATE_FIELD_NAME) for c in [e.code for e in validate_sf_document(d).errors]))

        # Unsupported type
        d = copy.deepcopy(doc)
        d["Fields_ENTITY1"][0]["type"] = "float"
        self.assertTrue(any(c in (E_INVALID_FIELDS, E_DUPLICATE_FIELD_NAME) for c in [e.code for e in validate_sf_document(d).errors]))

        # Strict bool-is-not-int / bool-is-not-number + type mismatches
        bad_cells = [
            (0, 123),       # string <- int
            (1, True),      # integer <- bool
            (1, 3.14),      # integer <- float
            (2, False),     # number <- bool
            (2, "3.14"),    # number <- str
            (3, 1),         # boolean <- int
            (4, {"a": 1}),  # array <- dict
            (5, [1, 2]),    # object <- list
        ]
        for col, bad_val in bad_cells:
            d = copy.deepcopy(doc)
            d["Values_ENTITY1"][0][col + 1] = bad_val
            res = validate_sf_document(d)
            self.assertFalse(res.valid, f"Expected type mismatch at col {col} with {bad_val!r}")
            self.assertIn(E_TYPE_MISMATCH, [e.code for e in res.errors])

        # Row width mismatch and non-list row
        d = copy.deepcopy(doc)
        d["Values_ENTITY_TEST2"][0] = ["too", "many"]
        self.assertIn(E_RECORD_LENGTH_MISMATCH, [e.code for e in validate_sf_document(d).errors])

        d = copy.deepcopy(doc)
        d["Values_ENTITY_TEST2"][0] = "not-a-row"
        self.assertIn(E_INVALID_VALUES, [e.code for e in validate_sf_document(d).errors])


class TestSF105IntegrityAndUUIDs(unittest.TestCase):
    def test_105sf_uuid_and_fk_schema_rules(self) -> None:
        doc, dept_id, emp_id, log_id = _sample_105sf_org()
        self.assertTrue(validate_sf_document(doc).valid)
        self.assertTrue(sf_validator_validate_document(doc).is_valid)
        self.assertTrue(validate_bejson(doc).valid)
        self.assertEqual(sf_validator_check_referential_integrity(doc), [])

        # Implicit record_uuid forbidden in Fields_<E>
        d = copy.deepcopy(doc)
        d["Fields_Departments"].append({"name": "record_uuid", "type": "string", "field_uuid": str(uuid.uuid4())})
        self.assertIn(E_RESERVED_KEY_COLLISION, [e.code for e in validate_sf_document(d).errors])

        # Duplicate field name in 105SF -> E_DUPLICATE_FIELD_NAME
        d = copy.deepcopy(doc)
        d["Fields_Departments"][1]["name"] = "name"
        self.assertIn(E_DUPLICATE_FIELD_NAME, [e.code for e in validate_sf_document(d).errors])

        # Same field name across DIFFERENT entities is valid ("name" is in both Departments & Employees)
        self.assertEqual(doc["Fields_Departments"][0]["name"], "name")
        self.assertEqual(doc["Fields_Employees"][0]["name"], "name")

        # Invalid/missing field_uuid -> E_FIELD_INTEGRITY_MISMATCH
        for bad_u in (None, "", "not-a-uuid", str(uuid.uuid1())):
            d = copy.deepcopy(doc)
            d["Fields_Departments"][0]["field_uuid"] = bad_u
            self.assertIn(E_FIELD_INTEGRITY_MISMATCH, [e.code for e in validate_sf_document(d).errors])

        # Duplicate field_uuid across entities -> E_DUPLICATE_FIELD_UUID
        d = copy.deepcopy(doc)
        d["Fields_AuditLogs"][0]["field_uuid"] = doc["Fields_Departments"][0]["field_uuid"]
        self.assertIn(E_DUPLICATE_FIELD_UUID, [e.code for e in validate_sf_document(d).errors])

        # Invalid record_uuid at row[0] -> E_RECORD_NOT_FOUND
        d = copy.deepcopy(doc)
        d["Values_Departments"][0][0] = "bad-uuid"
        self.assertIn(E_RECORD_NOT_FOUND, [e.code for e in validate_sf_document(d).errors])

        # Duplicate record_uuid within same entity & across entities -> E_SF_DUPLICATE_RECORD_UUID
        d = copy.deepcopy(doc)
        d["Values_Departments"].append([dept_id, "DupDept", 1.0])
        self.assertIn(E_SF_DUPLICATE_RECORD_UUID, [e.code for e in validate_sf_document(d).errors])

        d = copy.deepcopy(doc)
        d["Values_AuditLogs"][0][0] = emp_id
        self.assertIn(E_SF_DUPLICATE_RECORD_UUID, [e.code for e in validate_sf_document(d).errors])

        # FK schema violations
        d = copy.deepcopy(doc)
        d["Fields_Employees"][1]["fk_target_entity"] = "NoSuchEntity"
        self.assertIn(E_MFDB_FK_TARGET_ENTITY_UNKNOWN, [e.code for e in validate_sf_document(d).errors])

        d = copy.deepcopy(doc)
        d["Fields_Employees"][1]["type"] = "integer"
        self.assertIn(E_MFDB_FK_INVALID_ON_DELETE, [e.code for e in validate_sf_document(d).errors])

        d = copy.deepcopy(doc)
        d["Fields_Employees"][1]["fk_on_delete"] = "explode"
        self.assertIn(E_MFDB_FK_INVALID_ON_DELETE, [e.code for e in validate_sf_document(d).errors])

        d = copy.deepcopy(doc)
        d["Fields_Departments"][0]["fk_on_delete"] = "cascade"
        self.assertIn(E_MFDB_FK_INVALID_ON_DELETE, [e.code for e in validate_sf_document(d).errors])

        # Dangling FK -> E_MFDB_FK_UNRESOLVED (strict_fk=True catches, strict_fk=False skips)
        d = copy.deepcopy(doc)
        d["Values_AuditLogs"][0][2] = str(uuid.uuid4())
        self.assertIn(E_MFDB_FK_UNRESOLVED, [e.code for e in validate_sf_document(d, strict_fk=True).errors])
        self.assertTrue(validate_sf_document(d, strict_fk=False).valid)
        self.assertEqual(len(sf_validator_check_referential_integrity(d)), 1)


class TestSFCoreCRUDAndFieldMap(unittest.TestCase):
    def test_define_field_and_create_document_guards(self) -> None:
        with self.assertRaises(SFCoreError):
            sf_core_define_field("_bad", "string")
        with self.assertRaises(SFCoreError):
            sf_core_define_field("record_uuid", "string", format_version="105SF")
        with self.assertRaises(SFCoreError):
            sf_core_define_field("x", "float")
        with self.assertRaises(SFCoreError):
            sf_core_define_field("fk", "integer", fk_target_entity="A", fk_on_delete="cascade")
        with self.assertRaises(SFCoreError):
            sf_core_define_field("fk", "string", fk_target_entity="A", fk_on_delete="bad")
        with self.assertRaises(SFCoreError):
            sf_core_create_document({"OnlyOne": [sf_core_define_field("x", "string")]})

    def test_two_level_field_map_and_auto_refresh(self) -> None:
        doc, dept_id, emp_id, _ = _sample_105sf_org()
        fmap = sf_core_get_field_map(doc)
        self.assertTrue(sf_core_field_map_is_fresh(doc, fmap))
        self.assertEqual(fmap["by_entity"]["Departments"]["row_width"], 3)
        self.assertEqual(fmap["by_entity"]["Employees"]["by_name_row"], {"name": 1, "dept_fk": 2, "manager_fk": 3})

        dept_name_fuuid = doc["Fields_Departments"][0]["field_uuid"]
        self.assertEqual(fmap["by_uuid"][dept_name_fuuid], ("Departments", 1))
        self.assertEqual(fmap["by_entity"]["Departments"]["by_uuid"][dept_name_fuuid], 1)

        # Mutate schema -> old field_map goes stale, CRUD auto-refreshes transparently
        doc["Fields_Departments"].append(sf_core_define_field("code", "string"))
        doc["Values_Departments"][0].append("ENG")
        self.assertFalse(sf_core_field_map_is_fresh(doc, fmap))
        new_id = sf_core_add_record(doc, "Departments", {"name": "Ops", "budget": 50000, "code": "OPS"}, field_map=fmap)
        self.assertEqual(sf_core_get_by_uuid(doc, "Departments", new_id)["code"], "OPS")


    def test_self_maintaining_cache_born_warm_transaction_and_core_dispatch(self) -> None:
        doc, dept_id, _, _ = _sample_105sf_org()
        # Born warm on create
        self.assertIn("_bejson_field_map", doc)
        self.assertTrue(sf_core_field_map_is_fresh(doc))
        first_ref = sf_core_get_field_map(doc)
        # Cache hit returns exact same dict object (no rebuild on hot path)
        self.assertIs(sf_core_get_field_map(doc), first_ref)
        self.assertIs(bejson_core_get_field_map(doc), first_ref)

        # Mutate schema inside sf_core_transaction -> clean rebuild on exit
        with sf_core_transaction(doc):
            doc["Fields_Departments"].append(sf_core_define_field("tier", "integer"))
            doc["Values_Departments"][0].append(1)
            self.assertFalse(sf_core_field_map_is_fresh(doc))
        rebuilt = sf_core_get_field_map(doc)
        self.assertIsNot(rebuilt, first_ref)
        self.assertTrue(sf_core_field_map_is_fresh(doc))
        self.assertEqual(rebuilt["by_entity"]["Departments"]["by_name_row"]["tier"], 3)

        # sf_core_serialize strips all runtime keys
        clean = sf_core_serialize(doc)
        self.assertFalse(any(k.startswith("_") for k in clean))
        self.assertTrue(validate_sf_document(clean, persisted=True).valid)


    def test_add_update_and_predicate_queries(self) -> None:
        doc, dept_id, emp_id, _ = _sample_105sf_org()

        # Duplicate record_uuid blocked on add
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_add_record(doc, "Departments", {"name": "Dup", "budget": 0}, record_uuid=dept_id)
        self.assertEqual(ctx.exception.code, E_SF_DUPLICATE_RECORD_UUID)

        # Dangling FK blocked on add & update; row remains untouched on failed update
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_add_record(doc, "Employees", {"name": "Bob", "dept_fk": str(uuid.uuid4())})
        self.assertEqual(ctx.exception.code, E_MFDB_FK_UNRESOLVED)

        before_emp = copy.deepcopy(sf_core_get_by_uuid(doc, "Employees", emp_id))
        with self.assertRaises(SFCoreError):
            sf_core_update_record(doc, "Employees", emp_id, {"name": "Changed", "dept_fk": str(uuid.uuid4())})
        self.assertEqual(sf_core_get_by_uuid(doc, "Employees", emp_id), before_emp)

        # Missing record_uuid on update returns False
        self.assertFalse(sf_core_update_record(doc, "Employees", str(uuid.uuid4()), {"name": "Ghost"}))

        # Predicate filter
        sf_core_add_record(doc, "Employees", {"name": "Grace", "dept_fk": dept_id, "manager_fk": emp_id})
        filtered = sf_core_get_records(doc, "Employees", lambda r: r["manager_fk"] == emp_id)
        self.assertEqual([r["name"] for r in filtered], ["Grace"])


class TestSFAtomicCascadesAndCycles(unittest.TestCase):
    def test_deep_4_tier_cascade_and_diamond_dag(self) -> None:
        # Diamond DAG: Root -> Left, Root -> Right, Left -> Leaf, Right -> Leaf (all cascade)
        doc = sf_core_create_document(
            {
                "Root": [sf_core_define_field("name", "string")],
                "Left": [sf_core_define_field("root_fk", "string", fk_target_entity="Root", fk_on_delete="cascade")],
                "Right": [sf_core_define_field("root_fk", "string", fk_target_entity="Root", fk_on_delete="cascade")],
                "Leaf": [
                    sf_core_define_field("left_fk", "string", fk_target_entity="Left", fk_on_delete="cascade"),
                    sf_core_define_field("right_fk", "string", fk_target_entity="Right", fk_on_delete="cascade"),
                ],
            }
        )
        r = sf_core_add_record(doc, "Root", {"name": "R"})
        l = sf_core_add_record(doc, "Left", {"root_fk": r})
        ri = sf_core_add_record(doc, "Right", {"root_fk": r})
        lf = sf_core_add_record(doc, "Leaf", {"left_fk": l, "right_fk": ri})

        report = sf_core_delete_record(doc, "Root", r)
        self.assertEqual(report["deleted"], {"Root": [r], "Left": [l], "Right": [ri], "Leaf": [lf]})
        for ent in doc["Records_Type"]:
            self.assertEqual(doc[f"Values_{ent}"], [])
        self.assertTrue(validate_sf_document(doc).valid)

    def test_deep_restrict_rolls_back_entire_cascade_and_null_plan(self) -> None:
        # A -cascade-> B -restrict-> C, and A -null-> D
        doc = sf_core_create_document(
            {
                "A": [sf_core_define_field("label", "string")],
                "B": [sf_core_define_field("a_fk", "string", fk_target_entity="A", fk_on_delete="cascade")],
                "C": [sf_core_define_field("b_fk", "string", fk_target_entity="B", fk_on_delete="restrict")],
                "D": [sf_core_define_field("a_fk", "string", fk_target_entity="A", fk_on_delete="null")],
            }
        )
        a = sf_core_add_record(doc, "A", {"label": "A1"})
        b = sf_core_add_record(doc, "B", {"a_fk": a})
        sf_core_add_record(doc, "C", {"b_fk": b})
        sf_core_add_record(doc, "D", {"a_fk": a})
        snapshot = copy.deepcopy(doc)

        with self.assertRaises(SFCoreError) as ctx:
            sf_core_delete_record(doc, "A", a)
        self.assertEqual(ctx.exception.code, E_MFDB_FK_RESTRICT_VIOLATION)
        self.assertEqual(doc, snapshot)  # Atomic: A, B, C, and D all untouched

    def test_self_ref_tree_cascades_and_3_node_cycle_rolls_back(self) -> None:
        # Acyclic self-reference: CEO -> VP -> Dev
        tree = sf_core_create_document(
            {
                "Staff": [
                    sf_core_define_field("name", "string"),
                    sf_core_define_field("boss_fk", "string", fk_target_entity="Staff", fk_on_delete="cascade"),
                ],
                "Badges": [sf_core_define_field("staff_fk", "string", fk_target_entity="Staff", fk_on_delete="null")],
            }
        )
        ceo = sf_core_add_record(tree, "Staff", {"name": "CEO", "boss_fk": None})
        vp = sf_core_add_record(tree, "Staff", {"name": "VP", "boss_fk": ceo})
        dev = sf_core_add_record(tree, "Staff", {"name": "Dev", "boss_fk": vp})
        badge = sf_core_add_record(tree, "Badges", {"staff_fk": dev})

        rep = sf_core_delete_record(tree, "Staff", ceo)
        self.assertEqual(set(rep["deleted"]["Staff"]), {ceo, vp, dev})
        self.assertIsNone(sf_core_get_by_uuid(tree, "Badges", badge)["staff_fk"])

        # 3-node cycle: N1 -> N2 -> N3 -> N1
        cyc = sf_core_create_document(
            {
                "N1": [sf_core_define_field("n3_fk", "string", fk_target_entity="N3", fk_on_delete="cascade")],
                "N2": [sf_core_define_field("n1_fk", "string", fk_target_entity="N1", fk_on_delete="cascade")],
                "N3": [sf_core_define_field("n2_fk", "string", fk_target_entity="N2", fk_on_delete="cascade")],
            }
        )
        u1 = sf_core_add_record(cyc, "N1", {"n3_fk": None})
        u2 = sf_core_add_record(cyc, "N2", {"n1_fk": u1})
        u3 = sf_core_add_record(cyc, "N3", {"n2_fk": u2})
        sf_core_update_record(cyc, "N1", u1, {"n3_fk": u3})
        snapshot = copy.deepcopy(cyc)

        with self.assertRaises(SFCascadeCycleError) as ctx:
            sf_core_delete_record(cyc, "N1", u1)
        self.assertEqual(ctx.exception.code, E_MFDB_FK_CASCADE_CYCLE)
        self.assertEqual(cyc, snapshot)


class TestSFDiskIOAndScale(unittest.TestCase):
    def test_atomic_write_strips_in_memory_keys_and_handles_unicode(self) -> None:
        doc, dept_id, _, _ = _sample_105sf_org()
        sf_core_update_record(doc, "Departments", dept_id, {"name": "R&D — Ωmega 🚀"})
        doc["_bejson_field_map"] = {"stale": True}

        with tempfile.TemporaryDirectory(prefix="sf_io_") as tmpdir:
            target = Path(tmpdir) / "nested" / "store.105sf.bejson"
            sf_core_atomic_write(target, doc)
            raw = json.loads(target.read_text(encoding="utf-8"))
            self.assertNotIn("_bejson_field_map", raw)
            self.assertTrue(validate_sf_file(target).valid)
            self.assertTrue(sf_validator_validate_file(target).valid)
            self.assertTrue(validate_bejson(str(target), is_file=True).valid)
            loaded = sf_core_load_file(target)
            self.assertEqual(sf_core_get_by_uuid(loaded, "Departments", dept_id)["name"], "R&D — Ωmega 🚀")

            # Missing & corrupt files return clean E_INVALID_JSON
            self.assertFalse(validate_sf_file(Path(tmpdir) / "missing.bejson").valid)
            bad_file = Path(tmpdir) / "corrupt.bejson"
            bad_file.write_text("{not valid json", encoding="utf-8")
            self.assertIn(E_INVALID_JSON, [e.code for e in validate_sf_file(bad_file).errors])

    def test_scale_1000_records_zero_null_padding_and_cascade(self) -> None:
        doc = sf_core_create_document(
            {
                "Tenants": [sf_core_define_field("slug", "string")],
                "Projects": [
                    sf_core_define_field("title", "string"),
                    sf_core_define_field("tenant_fk", "string", fk_target_entity="Tenants", fk_on_delete="cascade"),
                ],
                "Tasks": [
                    sf_core_define_field("seq", "integer"),
                    sf_core_define_field("project_fk", "string", fk_target_entity="Projects", fk_on_delete="cascade"),
                ],
                "Comments": [
                    sf_core_define_field("text", "string"),
                    sf_core_define_field("task_fk", "string", fk_target_entity="Tasks", fk_on_delete="cascade"),
                ],
            }
        )
        fmap = sf_core_get_field_map(doc)
        tenants = [sf_core_add_record(doc, "Tenants", {"slug": f"t{i}"}, field_map=fmap) for i in range(5)]
        projects = [
            sf_core_add_record(doc, "Projects", {"title": f"p{i}", "tenant_fk": tenants[i % 5]}, field_map=fmap)
            for i in range(25)
        ]
        tasks = [
            sf_core_add_record(doc, "Tasks", {"seq": i, "project_fk": projects[i % 25]}, field_map=fmap)
            for i in range(250)
        ]
        for i in range(720):
            sf_core_add_record(doc, "Comments", {"text": f"c{i}", "task_fk": tasks[i % 250]}, field_map=fmap)

        # Total = 5 + 25 + 250 + 720 = 1,000 records; zero null padding anywhere
        self.assertTrue(validate_sf_document(doc).valid)
        for ent in doc["Records_Type"]:
            for row in doc[f"Values_{ent}"]:
                self.assertNotIn(None, row)

        # Cascade-deleting 1 tenant removes its 1/5th slice cleanly
        rep = sf_core_delete_record(doc, "Tenants", tenants[0], field_map=fmap)
        self.assertEqual(len(rep["deleted"]["Tenants"]), 1)
        self.assertEqual(len(rep["deleted"]["Projects"]), 5)
        self.assertEqual(len(rep["deleted"]["Tasks"]), 50)
        self.assertEqual(len(rep["deleted"]["Comments"]), 144)
        self.assertTrue(validate_sf_document(doc).valid)


    def test_17_write_time_type_and_uuid_enforcement(self) -> None:
        doc = sf_core_create_document({
            "Parent": [
                sf_core_define_field("label", "string"),
                sf_core_define_field("count", "integer"),
            ],
            "Child": [
                sf_core_define_field("parent_fk", "string", fk_target_entity="Parent", fk_on_delete="cascade"),
            ],
        })
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_add_record(doc, "Parent", {"label": "ok", "count": True})
        self.assertEqual(ctx.exception.code, E_TYPE_MISMATCH)
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_add_record(doc, "Parent", {"label": "ok", "count": "not-an-int"})
        self.assertEqual(ctx.exception.code, E_TYPE_MISMATCH)
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_add_record(doc, "Parent", {"label": "ok", "count": 1}, record_uuid="not-a-uuid")
        self.assertEqual(ctx.exception.code, E_RECORD_NOT_FOUND)
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_define_field("bad", "string", field_uuid="not-a-uuid")
        self.assertEqual(ctx.exception.code, E_FIELD_INTEGRITY_MISMATCH)
        pid = sf_core_add_record(doc, "Parent", {"label": "ok", "count": 5})
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_update_record(doc, "Parent", pid, {"count": False})
        self.assertEqual(ctx.exception.code, E_TYPE_MISMATCH)
        self.assertEqual(sf_core_get_by_uuid(doc, "Parent", pid)["count"], 5)


    def test_19_bulk_insert_o_n_uuid_index_performance(self) -> None:
        import time
        doc = sf_core_create_document({
            "Parent": [sf_core_define_field("n", "integer")],
            "Child": [sf_core_define_field("p_fk", "string", fk_target_entity="Parent", fk_on_delete="cascade")],
        })
        t0 = time.perf_counter()
        p_ids = [sf_core_add_record(doc, "Parent", {"n": i}) for i in range(1000)]
        for i in range(1000):
            sf_core_add_record(doc, "Child", {"p_fk": p_ids[i]})
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 2.0, f"Bulk 2000-row SF insert too slow: {elapsed:.3f}s")
        self.assertEqual(len(doc["Values_Parent"]), 1000)
        self.assertEqual(len(doc["Values_Child"]), 1000)


    def test_20_rejects_nan_infinity_and_corrupt_utf8(self) -> None:
        doc = sf_core_create_document({
            "Metric": [sf_core_define_field("val", "number")],
            "Tag": [sf_core_define_field("name", "string")],
        })
        for bad_num in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(SFCoreError) as ctx:
                sf_core_add_record(doc, "Metric", {"val": bad_num})
            self.assertEqual(ctx.exception.code, E_TYPE_MISMATCH)
        mid = sf_core_add_record(doc, "Metric", {"val": 1.25})
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_update_record(doc, "Metric", mid, {"val": float("nan")})
        self.assertEqual(ctx.exception.code, E_TYPE_MISMATCH)
        with tempfile.TemporaryDirectory() as td:
            bad_bin = Path(td) / "corrupt.bejson"
            bad_bin.write_bytes(b"\xff\xfe\x00\x01")
            res = validate_sf_file(bad_bin)
            self.assertFalse(res.valid)
            self.assertEqual(res.errors[0].code, E_INVALID_JSON)
            with self.assertRaises(SFCoreError) as ctx:
                sf_core_load_file(bad_bin)
            self.assertEqual(ctx.exception.code, E_INVALID_JSON)
            nan_file = Path(td) / "nan.bejson"
            nan_file.write_text(
                '{"Format":"BEJSON","Format_Version":"105SF","Format_Creator":"Elton Boehnen",'
                '"Records_Type":["A","B"],"Fields_A":[{"name":"v","type":"number"}],"Values_A":[[NaN]],'
                '"Fields_B":[{"name":"k","type":"string"}],"Values_B":[]}',
                encoding="utf-8",
            )
            res_nan = validate_sf_file(nan_file)
            self.assertFalse(res_nan.valid)

    def test_21_deep_cascade_chain_no_recursion_dos(self) -> None:
        doc = sf_core_create_document({
            "Node": [sf_core_define_field("parent_fk", "string", fk_target_entity="Node", fk_on_delete="cascade")],
            "Meta": [sf_core_define_field("k", "string")],
        })
        prev = sf_core_add_record(doc, "Node", {"parent_fk": None})
        root_id = prev
        for _ in range(1500):
            prev = sf_core_add_record(doc, "Node", {"parent_fk": prev})
        rep = sf_core_delete_record(doc, "Node", root_id)
        self.assertEqual(len(rep["deleted"]["Node"]), 1501)
        self.assertEqual(len(doc["Values_Node"]), 0)

    def test_22_diamond_cascade_and_restrict_order_independence(self) -> None:
        doc = sf_core_create_document({
            "A": [sf_core_define_field("name", "string")],
            "B": [sf_core_define_field("a_fk", "string", fk_target_entity="A", fk_on_delete="cascade")],
            "C": [
                sf_core_define_field("a_fk", "string", fk_target_entity="A", fk_on_delete="cascade"),
                sf_core_define_field("b_fk", "string", fk_target_entity="B", fk_on_delete="restrict"),
            ],
        })
        a_id = sf_core_add_record(doc, "A", {"name": "root"})
        b_id = sf_core_add_record(doc, "B", {"a_fk": a_id})
        c_id = sf_core_add_record(doc, "C", {"a_fk": a_id, "b_fk": b_id})
        # Deleting B alone must fail restrict because C survives
        with self.assertRaises(SFCoreError) as ctx:
            sf_core_delete_record(doc, "B", b_id)
        self.assertEqual(ctx.exception.code, E_MFDB_FK_RESTRICT_VIOLATION)
        # Deleting A must succeed because both B and C are in the cascade closure
        rep = sf_core_delete_record(doc, "A", a_id)
        self.assertEqual(rep["deleted"]["A"], [a_id])
        self.assertEqual(rep["deleted"]["B"], [b_id])
        self.assertEqual(rep["deleted"]["C"], [c_id])


if __name__ == "__main__":
    unittest.main()

# @bejson:mod id=bejson_state_management deps=bejson_core
"""
Library:         lib_bejson_Core_bejson_state_management.py
Family:          Core
Module Purpose:  Application state with undo history kept in one BEJSON 105SF document (StateNode + History).
Architecture:    BEJSON 105SF: ONE file holding 2+ dense entities (Fields_<E>/Values_<E>), document-wide unique UUIDv4 identity, zero null-padding.
Format_Scope:    105SF only (single file; NOT MFDB)
Version:         3.0.0
Release_Version: 320
Date:            2026-12-09
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   62c52586-0ab3-447c-8235-aaac509f1064
"""

import json
import threading
from datetime import datetime, timezone
from lib_bejson_Core_bejson_core import (
    sf_core_define_field,
    sf_core_create_document,
    sf_core_add_record,
    sf_core_serialize,
)


class BEJSONState:
    """
    Mirror of lib_bejson_Core_bejson_state.js
    Python/Flask-compatible state management using ONE BEJSON 105SF document
    (StateNode + History entities).
    """

    def __init__(self, schema_name="AppState", initial_state=None):
        self.schema_name = schema_name
        self.bejson = sf_core_create_document({
            "StateNode": [
                sf_core_define_field("key", "string"),
                sf_core_define_field("value", "string"),
            ],
            "History": [
                sf_core_define_field("timestamp", "string"),
                sf_core_define_field("snapshot", "string"),
            ],
        })
        self._lock = threading.RLock()
        self._state = dict(initial_state) if initial_state else {}
        self._history_index = -1
        with self._lock:
            self._sync_to_bejson()
            self._save_history()

    @property
    def state(self):
        with self._lock:
            return dict(self._state)

    def set(self, key, value):
        with self._lock:
            self._state[key] = value
            self._sync_to_bejson()
            self._save_history()

    def get(self, key, default=None):
        with self._lock:
            return self._state.get(key, default)

    def _sync_to_bejson(self):
        with self._lock:
            self.bejson["Values_StateNode"] = []
            for key, value in self._state.items():
                sf_core_add_record(self.bejson, "StateNode", {
                    "key": str(key),
                    "value": json.dumps(value),
                })

    def _save_history(self):
        with self._lock:
            snapshot = json.dumps(self._state)
            timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            sf_core_add_record(self.bejson, "History", {
                "timestamp": timestamp,
                "snapshot": snapshot,
            })
            self._history_index = len(self.bejson["Values_History"]) - 1

    def undo(self):
        with self._lock:
            history_rows = self.bejson.get("Values_History", [])
            if self._history_index <= 0:
                return False
            self._history_index -= 1
            # Values_History row layout: [record_uuid, timestamp, snapshot]
            self._state = json.loads(history_rows[self._history_index][2])
            self._sync_to_bejson()
            return True

    def export_bejson(self):
        with self._lock:
            return sf_core_serialize(self.bejson)
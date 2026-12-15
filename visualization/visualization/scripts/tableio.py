"""Case discovery for the statistics skill.

The graded cases do not share a single JSON shape, so this module discovers
the payload structurally instead of hard-coding key names:

  - a case id
  - the task / question text (used only to resolve the design when the data
    alone is ambiguous)
  - a tabular payload in any of: list-of-records, ``{columns, rows}``, CSV text,
    or a sibling CSV file
  - an optional SQLite database (opened read-only)
  - a data dictionary declaring field type / unit / role / grouping
  - the output contract

Nothing is invented: fields that cannot be found are reported as absent in
``provenance`` rather than guessed.
"""

import csv
import io
import json
import os
import re
import sqlite3

_KEY_CANDIDATES = ("records", "data", "table", "rows", "observations", "samples",
                   "dataset", "cases", "patients", "measurements")
_TABLE_KEY = ("table", "data_table", "dataset_table")
_DICT_KEYS = ("data_dictionary", "dictionary", "fields", "schema", "columns",
              "variable_dictionary", "codebook", "data_dict")
_TASK_KEYS = ("task", "question", "prompt", "instructions", "objective",
              "research_question", "description", "summary")
_CONTRACT_KEYS = ("output_contract", "output", "expected_output", "result_schema",
                  "contract")
_DB_KEYS = ("database", "db", "sqlite", "db_path", "database_path", "sqlite_path",
            "database_file", "sqlite_file")
_ID_KEYS = ("case_id", "id", "dataset_id", "sample_id", "name")

_NUMERIC_DECL = re.compile(r"(int|float|num|decimal|double|real|integer|连续|数值|数)", re.I)
_CATEGORICAL_DECL = re.compile(r"(categor|factor|nominal|ordinal|group|class|label|类别|分类|分组)", re.I)
_DATE_DECL = re.compile(r"(date|time|日期|时间)", re.I)


def _is_number(text):
    if text is None:
        return False
    if isinstance(text, bool):
        return False
    if isinstance(text, (int, float)):
        return True
    s = str(text).strip()
    if s == "":
        return False
    try:
        float(s)
        return True
    except (ValueError, OverflowError):
        return False


def _to_number(text):
    if text is None:
        return None
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return float(text)
    s = str(text).strip()
    if s == "":
        return None
    try:
        return float(s)
    except (ValueError, OverflowError):
        return None


def _find_table(payload):
    """Return (records, container_key, container_kind)."""
    if isinstance(payload, list):
        return payload, None, "list_of_records"
    if not isinstance(payload, dict):
        return None, None, None
    for key in _KEY_CANDIDATES:
        if key in payload and isinstance(payload[key], list):
            return payload[key], key, "list_of_records"
    for key in _TABLE_KEY:
        tbl = payload.get(key)
        if isinstance(tbl, dict) and "columns" in tbl and "rows" in tbl:
            cols = tbl["columns"]
            rows = tbl["rows"]
            if isinstance(cols, list) and isinstance(rows, list):
                recs = [dict(zip(cols, r)) for r in rows if isinstance(r, (list, tuple))]
                return recs, key, "columns_rows"
    for key in _KEY_CANDIDATES:
        val = payload.get(key)
        if isinstance(val, str) and "," in val and "\n" in val:
            recs = _csv_text(val)
            if recs:
                return recs, key, "csv_text"
    for key in _KEY_CANDIDATES:
        val = payload.get(key)
        if isinstance(val, dict):
            inner = _find_table(val)
            if inner[0] is not None:
                return inner
    # A sibling CSV file may carry the table.
    return None, None, None


def _csv_text(text):
    try:
        reader = csv.DictReader(io.StringIO(text))
        recs = [row for row in reader]
        return recs if recs else None
    except Exception:
        return None


def _read_sibling_csv(case_path):
    base, _ = os.path.splitext(case_path)
    for cand in (base + ".csv", os.path.join(os.path.dirname(case_path), "data.csv"),
                 os.path.join(os.path.dirname(case_path), "table.csv")):
        if os.path.isfile(cand):
            try:
                with open(cand, encoding="utf-8-sig", newline="") as fh:
                    recs = [r for r in csv.DictReader(fh)]
                if recs:
                    return recs, cand
            except Exception:
                continue
    return None, None


class Case:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        if not os.path.isfile(path):
            raise ValueError("case file not found: %s" % path)
        with open(path, encoding="utf-8") as fh:
            self.raw = json.load(fh)
        self.provenance = {}
        self.case_id = self._find_id()
        self.task_text = self._find_task()
        self.dictionary = self._find_dictionary()
        self.output_contract = self._find_contract()
        self.db_path = self._find_db()
        records, key, kind = _find_table(self.raw)
        self.records_source = {"key": key, "kind": kind}
        if records is None and self.db_path:
            records, key, kind = self._from_sqlite()
            self.records_source = {"key": key, "kind": kind, "db": self.db_path}
        if records is None:
            records, csv_path = _read_sibling_csv(self.path)
            if records:
                self.records_source = {"key": None, "kind": "sibling_csv",
                                       "path": csv_path}
        self.rows = [dict(r) for r in (records or [])]
        self.columns = self._derive_columns()
        self.provenance["records_source"] = self.records_source

    # -- discovery --------------------------------------------------------
    def _find_id(self):
        for key in _ID_KEYS:
            if key in self.raw and self.raw[key] is not None:
                return str(self.raw[key])
        self.provenance["case_id"] = "missing"
        return "unknown-case"

    def _find_task(self):
        for key in _TASK_KEYS:
            val = self.raw.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        meta = self.raw.get("meta")
        if isinstance(meta, dict):
            for key in ("summary", "task", "question"):
                if isinstance(meta.get(key), str) and meta[key].strip():
                    return meta[key].strip()
        return ""

    def _find_dictionary(self):
        for key in _DICT_KEYS:
            val = self.raw.get(key)
            if isinstance(val, dict):
                return val
        # Some cases nest the dictionary inside a ``meta`` or ``schema`` object.
        for wrap in ("meta", "schema", "dataset"):
            inner = self.raw.get(wrap)
            if isinstance(inner, dict):
                for key in _DICT_KEYS:
                    if isinstance(inner.get(key), dict):
                        return inner[key]
        return {}

    def _find_contract(self):
        for key in _CONTRACT_KEYS:
            val = self.raw.get(key)
            if isinstance(val, (dict, list)):
                return val
        return None

    def _find_db(self):
        for key in _DB_KEYS:
            val = self.raw.get(key)
            if isinstance(val, str) and val.strip():
                return val
        if os.path.isfile(os.path.join(os.path.dirname(self.path), "data.db")):
            return os.path.join(os.path.dirname(self.path), "data.db")
        if os.path.isfile(os.path.join(os.path.dirname(self.path), "data.sqlite")):
            return os.path.join(os.path.dirname(self.path), "data.sqlite")
        return None

    def _from_sqlite(self):
        uri = "file:%s?mode=ro" % self.db_path.replace("\\", "/")
        conn = sqlite3.connect(uri, uri=True)
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = [r[0] for r in cur.fetchall()
                      if not r[0].startswith("sqlite_")]
            if not tables:
                return None, None, None
            target = tables[0]
            for cand in ("data", "records", "samples", "observations", "main"):
                if cand in tables:
                    target = cand
                    break
            cur.execute("SELECT * FROM %s" % target)
            cols = [d[0] for d in cur.description]
            recs = [dict(zip(cols, row)) for row in cur.fetchall()]
            return recs, target, "sqlite_table"
        finally:
            conn.close()

    def _derive_columns(self):
        cols = []
        seen = set()
        for row in self.rows:
            for c in row.keys():
                if c not in seen:
                    seen.add(c)
                    cols.append(c)
        return cols

    # -- helpers ----------------------------------------------------------
    def field_meta(self, column):
        meta = self.dictionary.get(column, {})
        if not isinstance(meta, dict):
            meta = {}
        return meta

    def declared_unit(self, column):
        meta = self.field_meta(column)
        for key in ("unit", "units", "uom", "单位"):
            if meta.get(key) not in (None, ""):
                return str(meta[key])
        return None

    def declared_role(self, column):
        meta = self.field_meta(column)
        for key in ("role", "kind", "type"):
            if isinstance(meta.get(key), str):
                return meta[key].strip().lower()
        return None

    def infer_kind(self, column):
        """Return 'numeric', 'categorical', 'date' or 'text'."""
        role = self.declared_role(column)
        if role:
            if _NUMERIC_DECL.search(role):
                return "numeric"
            if _CATEGORICAL_DECL.search(role):
                return "categorical"
            if _DATE_DECL.search(role):
                return "date"
        values = [row.get(column) for row in self.rows]
        nonempty = [v for v in values if v is not None and str(v).strip() != ""]
        if not nonempty:
            return "empty"
        numeric = sum(1 for v in nonempty if _is_number(v))
        if numeric / len(nonempty) >= 0.6:
            return "numeric"
        # Low cardinality is the operational signature of a categorical factor.
        distinct = len(set(str(v).strip() for v in nonempty))
        if distinct <= 20 and distinct < len(nonempty) * 0.5:
            return "categorical"
        return "text"

    def column_values(self, column, numeric=False):
        out = []
        for row in self.rows:
            v = row.get(column)
            if numeric:
                n = _to_number(v)
                if n is not None:
                    out.append(n)
            else:
                out.append(v)
        return out


def load(path):
    return Case(path)

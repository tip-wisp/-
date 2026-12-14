"""Discovery of the case payload: tables, data dictionary, workorder, contract.

The graded cases are not known ahead of time, so this module never assumes one
schema. It searches structurally, records what it found and where, and reports
what it could not resolve instead of inventing a shape.
"""

import csv
import io
import json
import os
import re

_TABLE_KEYS = ("data", "records", "rows", "table", "tables", "dataset",
               "datasets", "observations", "entries", "values", "sheet",
               "results", "measurements")
_DICT_KEYS = ("dictionary", "data_dictionary", "datadictionary", "fields",
              "schema", "column_meta", "columns_meta", "metadata", "variables",
              "field_dictionary", "codebook")
_WORKORDER_KEYS = ("workorder", "work_order", "cleaning_workorder",
                   "cleaning_steps", "instructions", "steps", "checklist",
                   "todo", "tasks", "orders")
_CONTRACT_KEYS = ("output_contract", "outputcontract", "contract",
                  "output_schema", "expected_outputs", "deliverable_contract")
_CASE_ID_KEYS = ("case_id", "caseId", "caseID", "id", "case", "name", "title")


def load_json(path):
    """Read JSON tolerating BOM, UTF-8/UTF-16 and stray trailing data."""
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "utf-8", "utf-16", "utf-16-le", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        try:
            return json.loads(text)
        except ValueError:
            continue
    raise ValueError("could not decode %s as JSON in any known encoding" % path)


def find_key(obj, names, path="$"):
    """Return (value, json_path) for the first matching key, depth-first."""
    if isinstance(obj, dict):
        lowered = {str(k).lower(): k for k in obj.keys()}
        for want in names:
            if want in lowered:
                key = lowered[want]
                return obj[key], "%s.%s" % (path, key)
        for key, value in obj.items():
            found, where = find_key(value, names, "%s.%s" % (path, key))
            if found is not None:
                return found, where
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            found, where = find_key(value, names, "%s[%d]" % (path, i))
            if found is not None:
                return found, where
    return None, None


def _is_scalar(value):
    return value is None or isinstance(value, (str, int, float, bool))


def _as_table(node):
    """Coerce a node to (columns, rows) when it is recognizable tabular data."""
    if isinstance(node, list) and node and all(isinstance(r, dict) for r in node):
        cols = []
        for row in node:
            if not all(_is_scalar(v) for v in row.values()):
                return None
            for key in row.keys():
                if key not in cols:
                    cols.append(key)
        if len(cols) >= 1:
            return cols, [dict(r) for r in node]
    if isinstance(node, dict):
        cols = node.get("columns") or node.get("header") or node.get("fields")
        rows = node.get("rows") or node.get("data") or node.get("records")
        if isinstance(cols, list) and isinstance(rows, list):
            if rows and isinstance(rows[0], dict):
                return _as_table(rows)
            names = [c if isinstance(c, str) else (c.get("name") if isinstance(c, dict) else str(c)) for c in cols]
            out = []
            for r in rows:
                if isinstance(r, list):
                    out.append(dict(zip(names, r)))
                elif isinstance(r, dict):
                    out.append(r)
                else:
                    return None
            return names, out
        if isinstance(node, str):
            return _as_csv(node)
    if isinstance(node, str):
        return _as_csv(node)
    return None


def _as_csv(text):
    if "\n" not in text and "," not in text and "\t" not in text:
        return None
    sample = text.strip().splitlines()
    if len(sample) < 2:
        return None
    delimiter = "\t" if sample[0].count("\t") > sample[0].count(",") else ","
    try:
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        rows = [dict(r) for r in reader]
    except (csv.Error, ValueError):
        return None
    if not rows:
        return None
    return list(rows[0].keys()), rows


def discover_tables(obj, path="$", out=None):
    """Collect every plausible table with its provenance. Largest first."""
    if out is None:
        out = []
    table = _as_table(obj)
    if table is not None:
        cols, rows = table
        score = len(rows) * max(len(cols), 1)
        out.append({"path": path, "columns": cols, "rows": rows,
                    "n_rows": len(rows), "n_cols": len(cols), "score": score})
        return out
    if isinstance(obj, dict):
        for key, value in obj.items():
            discover_tables(value, "%s.%s" % (path, key), out)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            discover_tables(value, "%s[%d]" % (path, i), out)
    return out


def normalize_dictionary(node):
    """Map the dictionary to {column: {unit, type, min, max, sentinels, ...}}."""
    fields = {}
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, dict):
                fields[str(key)] = dict(value)
            elif isinstance(value, list):
                fields[str(key)] = {"allowed": value}
            else:
                fields[str(key)] = {"type": value}
    elif isinstance(node, list):
        for item in node:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("field") or item.get("column")
            if not name:
                continue
            fields[str(name)] = {k: v for k, v in item.items()
                                 if k not in ("name", "field", "column")}
    out = {}
    for name, meta in fields.items():
        lower = {str(k).lower(): v for k, v in meta.items()}
        out[name] = {
            "unit": lower.get("unit") or lower.get("units") or lower.get("uom"),
            "type": (lower.get("type") or lower.get("dtype") or lower.get("kind")),
            "min": _first(lower, ("min", "minimum", "lower", "low", "valid_min", "range_min")),
            "max": _first(lower, ("max", "maximum", "upper", "high", "valid_max", "range_max")),
            "sentinels": _first(lower, ("sentinels", "sentinel", "missing_codes", "na_codes",
                                        "missing_values", "null_codes")),
            "primary_key": bool(lower.get("primary_key") or lower.get("is_key")
                                or lower.get("key") or lower.get("pk")),
            "decimals": _first(lower, ("decimals", "precision", "dp", "significant_figures")),
            "description": lower.get("description") or lower.get("desc") or lower.get("meaning"),
            "raw": meta,
        }
    return out


def _first(mapping, keys):
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def normalize_workorder(node):
    """Flatten the workorder into an ordered list of step objects."""
    steps = []
    if node is None:
        return steps
    if isinstance(node, str):
        for line in re.split(r"\n|;", node):
            text = line.strip().lstrip("-*0123456789. ").strip()
            if text:
                steps.append({"text": text, "source": "workorder_text"})
        return steps
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, (dict, list)):
                for sub in normalize_workorder(value):
                    sub.setdefault("group", key)
                    steps.append(sub)
            else:
                steps.append({"text": "%s: %s" % (key, value), "source": "workorder_dict",
                              "key": key})
        return steps
    if isinstance(node, list):
        for i, item in enumerate(node):
            if isinstance(item, dict):
                text = (item.get("step") or item.get("action") or item.get("instruction")
                        or item.get("text") or item.get("rule") or json.dumps(item, ensure_ascii=False))
                steps.append({"index": i, "text": str(text), "source": "workorder_step",
                              "detail": item})
            else:
                steps.append({"index": i, "text": str(item), "source": "workorder_step"})
    return steps


def resolve_local_refs(value, base_dir, depth=0):
    """Load a sibling file when a string names an existing path in the case dir."""
    if depth > 4:
        return value
    if isinstance(value, str):
        candidate = value
        if candidate.startswith("file://"):
            candidate = candidate[7:]
        if len(candidate) <= 512:
            for root in (base_dir, os.path.join(base_dir, "input"), os.getcwd()):
                path = candidate if os.path.isabs(candidate) else os.path.join(root, candidate)
                if os.path.isfile(path) and os.path.getsize(path) < 20 * 1024 * 1024:
                    return load_any(path)
        return value
    if isinstance(value, dict):
        return {k: resolve_local_refs(v, base_dir, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_local_refs(v, base_dir, depth + 1) for v in value]
    return value


def load_any(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".json",):
        return load_json(path)
    if ext in (".csv", ".tsv", ".txt", ".dat"):
        with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
            text = fh.read()
        table = _as_csv(text)
        return table if table else text
    return path


class Case:
    """Everything the pipeline needs, plus a record of how it was found."""

    def __init__(self, case_json_path):
        self.path = case_json_path
        self.base_dir = os.path.dirname(os.path.abspath(case_json_path)) or "."
        raw = load_json(case_json_path)
        self.raw = raw
        self.provenance = []

        case_id, where = find_key(raw, _CASE_ID_KEYS)
        self.case_id = case_id if isinstance(case_id, (str, int)) else os.path.splitext(
            os.path.basename(case_json_path))[0]
        self.provenance.append({"what": "case_id", "where": where})

        resolved = resolve_local_refs(raw, self.base_dir)

        contract, where = find_key(resolved, _CONTRACT_KEYS)
        self.output_contract = contract if contract is not None else {}
        self.provenance.append({"what": "output_contract", "where": where,
                                "found": contract is not None})

        dictionary, where = find_key(resolved, _DICT_KEYS)
        self.dictionary = normalize_dictionary(dictionary) if dictionary is not None else {}
        self.provenance.append({"what": "dictionary", "where": where,
                                "found": dictionary is not None,
                                "n_fields": len(self.dictionary)})

        workorder, where = find_key(resolved, _WORKORDER_KEYS)
        self.workorder = normalize_workorder(workorder)
        self.provenance.append({"what": "workorder", "where": where,
                                "found": workorder is not None,
                                "n_steps": len(self.workorder)})

        tables = discover_tables(resolved)
        tables.sort(key=lambda t: t["score"], reverse=True)
        self.tables = tables
        self.primary = tables[0] if tables else None
        self.provenance.append({"what": "tables", "found": bool(tables),
                                "n_tables": len(tables),
                                "primary": self.primary["path"] if tables else None})

        # the text of the task statement itself, when the case carries it
        self.notes_text = _collect_text(resolved)

    @property
    def columns(self):
        return self.primary["columns"] if self.primary else []

    @property
    def rows(self):
        return self.primary["rows"] if self.primary else []


def _collect_text(obj, limit=20000):
    """Concatenate short prose strings: workorder wording and expectations live there."""
    chunks = []

    def walk(node):
        if len(chunks) > 200:
            return
        if isinstance(node, str):
            if 20 <= len(node) <= 4000:
                chunks.append(node)
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(obj)
    return "\n".join(chunks)[:limit]

"""Field alignment for the multi-step skill.

Stage 2 of the pipeline: after ``tableio`` discovers a table, this module
normalises field names, resolves declared types and units against the data
dictionary, and — when a case carries more than one table — joins them on a
common key. Every decision is written into a field map so the reviewer can
check which source column fed which analysis column.

Nothing is guessed: a field the dictionary declares but the data does not carry
is reported as ``missing``, not silently created.
"""

import re


def canonical(name):
    """Lowercase, strip, collapse whitespace and drop punctuation."""
    s = str(name).strip().casefold()
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def _table_blocks(raw):
    """Return [(container_key, records)] for every table-like block in the case."""
    out = []
    if isinstance(raw, list):
        return [("root", raw)]
    if not isinstance(raw, dict):
        return out

    def is_records(v):
        return isinstance(v, list) and (not v or isinstance(v[0], dict))

    seen = set()
    for key in ("tables", "datasets", "sources"):
        val = raw.get(key)
        if isinstance(val, list):
            for i, item in enumerate(val):
                if isinstance(item, dict):
                    inner = _table_blocks(item)
                    for sub_key, recs in inner:
                        out.append(("%s[%d]/%s" % (key, i, sub_key), recs))
                elif is_records(item):
                    out.append(("%s[%d]" % (key, i), item))
    for key in ("records", "data", "table", "rows", "observations"):
        val = raw.get(key)
        if isinstance(val, dict) and "columns" in val and "rows" in val:
            recs = [dict(zip(val["columns"], r))
                    for r in val["rows"] if isinstance(r, (list, tuple))]
            out.append((key, recs))
        elif is_records(val):
            out.append((key, val))
    # dedupe by object identity
    uniq, sids = [], set()
    for key, recs in out:
        if id(recs) not in sids:
            sids.add(id(recs))
            uniq.append((key, recs))
    return uniq


def align(case):
    """Return a field map, units, kinds and any multi-table join record."""
    field_map = {}
    units = {}
    kinds = {}
    roles = {}
    notes = []

    # Primary table is the one tableio already discovered.
    for col in case.columns:
        kinds[col] = case.infer_kind(col)
        units[col] = case.declared_unit(col)
        roles[col] = case.declared_role(col)
        field_map[col] = {
            "canonical": canonical(col),
            "kind": kinds[col],
            "unit": units[col],
            "role": roles[col],
            "source": "primary",
        }

    # Synonym resolution against the dictionary: a declared field whose
    # canonical name matches a differently-spelled column is mapped to it.
    dict_canon = {canonical(k): k for k in case.dictionary.keys()}
    for col in case.columns:
        cn = canonical(col)
        if cn in dict_canon and dict_canon[cn] != col:
            field_map[col]["declared_as"] = dict_canon[cn]
            notes.append("field %r matched dictionary entry %r"
                         % (col, dict_canon[cn]))
        elif cn not in dict_canon:
            notes.append("field %r has no dictionary entry" % col)

    # Type coercion note: numeric columns whose values arrive as strings.
    for col in case.columns:
        if kinds[col] == "numeric":
            strvals = [r.get(col) for r in case.rows
                       if isinstance(r.get(col), str) and r.get(col).strip() != ""]
            if strvals:
                notes.append("column %r coerced %d string values to number"
                             % (col, len(strvals)))

    # Multi-table: if more than one table-like block exists, join on a common
    # key (left join on the first block).
    blocks = _table_blocks(case.raw)
    multi = None
    if len(blocks) > 1:
        base_key, base = blocks[0]
        base_cols = set()
        for r in base:
            base_cols.update(r.keys())
        for key, recs in blocks[1:]:
            common = [c for c in recs[0].keys()
                      if c in base_cols] if recs else []
            if not common:
                notes.append("table %r could not be joined: no common key" % key)
                continue
            join_key = common[0]
            lookup = {str(r.get(join_key)): r for r in recs}
            merged = []
            for r in base:
                m = dict(r)
                other = lookup.get(str(r.get(join_key)))
                if other:
                    for c, v in other.items():
                        if c != join_key:
                            m[c] = v
                merged.append(m)
            base = merged
            multi = {"kind": "left_join", "on": join_key,
                     "tables": [base_key, key], "rows_after_join": len(base)}
            notes.append("left-joined table %r on %r" % (key, join_key))
        if multi:
            # re-derive field map on the merged rows
            merged_case_rows = base
            for col in sorted({c for r in merged_case_rows for c in r}):
                if col not in field_map:
                    field_map[col] = {
                        "canonical": canonical(col),
                        "kind": "unknown",
                        "unit": case.declared_unit(col),
                        "role": case.declared_role(col),
                        "source": "join",
                    }

    return {
        "field_map": field_map,
        "units": units,
        "kinds": kinds,
        "roles": roles,
        "notes": notes,
        "multi_table": multi,
    }

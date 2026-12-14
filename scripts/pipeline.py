"""The cleaning engine: dictionary-driven, audit-first, never imputing.

Design rules, in priority order:

1. A missing or invalid source value stays missing. It is classified, counted
   and reported, never filled from statistics.
2. Every mutation is reversible: the raw token is kept next to the cleaned one.
3. The report is generated from the same in-memory table that is emitted, so
   the numbers cannot drift from the result.
4. A rule is applied only when a source justifies it: the data dictionary, the
   workorder, or an explicit physical bound. Statistical findings are flags.
"""

import decimal
import hashlib
import json
import os
import re
import unicodedata

import parsing
import tableio

VERSION = "1.0.0"

ISSUE = {
    "encoding": "encoding_mojibake",
    "whitespace": "whitespace_anomaly",
    "units": "unit_converted",
    "unit_missing": "unit_absent",
    "unit_unknown": "unit_unrecognised",
    "unit_ambiguous": "unit_ambiguous",
    "not_detected": "missing_not_detected",
    "below_lod": "missing_below_lod",
    "entry_missing": "missing_entry_missing",
    "sentinel": "missing_invalid_sentinel",
    "unparseable": "unparseable_number",
    "date": "date_normalized",
    "date_bad": "unparsed_date",
    "number_format": "number_format_repaired",
    "approx": "value_approximate",
    "censored": "value_censored",
    "physical": "out_of_physical_range",
    "unit_error": "suspected_unit_error",
    "outlier": "statistical_outlier",
    "duplicate": "duplicate_record",
    "key_case": "key_format_inconsistent",
    "all_missing": "column_all_missing",
    "no_dictionary": "field_not_in_dictionary",
}

_KEY_NAME = re.compile(
    r"(^id$|_id$|^sample|sample_?no|sample_?code|specimen|subject|patient|"
    r"accession|record_?no|case_?no|station|site_?id|timestamp|datetime|date_time)",
    re.IGNORECASE,
)
_NUMERIC_HINT = re.compile(r"(int|float|num|decimal|double|real|integer|数值|数)", re.I)
_DATE_HINT = re.compile(r"(date|time|日期|时间)", re.I)


def _dec(value):
    """JSON-safe rendering of a Decimal: float when exact, else string."""
    if value is None:
        return None
    if not isinstance(value, decimal.Decimal):
        return value
    if value == value.to_integral_value() and abs(value) < decimal.Decimal("1e15"):
        return int(value)
    as_float = float(value)
    if decimal.Decimal(repr(as_float)) == value:
        return as_float
    return str(value)


def _norm_key(value):
    """Key normalization for duplicate detection: case, space, unicode, units."""
    if value is None:
        return ""
    text = str(value)
    text = parsing.repair_text(text)[0]
    text = unicodedata.normalize("NFKC", text)
    text = text.strip().casefold()
    text = re.sub(r"[\s\u00a0]+", " ", text)
    (num, unit) = parsing.split_value_unit(text)
    if unit:
        value_dec, _info = parsing.parse_number(num)
        if value_dec is not None:
            canon = parsing.canonical_unit(unit)
            return "%s|%s" % (value_dec.normalize(), canon)
    return text


def _sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


class Cleaner:
    def __init__(self, case):
        self.case = case
        self.rows = [dict(r) for r in case.rows]
        self.columns = list(case.columns)
        self.dictionary = case.dictionary
        self.issues = []
        self.changes = []
        self.field_stats = {}
        self.cleaned_rows = []
        self.excluded_rows = []
        self.self_check = {}
        self.warnings = []

    # -- helpers ---------------------------------------------------------
    def _issue(self, **kw):
        kw.setdefault("severity", "warning")
        self.issues.append(kw)

    def _change(self, row, column, before, after, reason, rule):
        self.changes.append({
            "row_index": row,
            "column": column,
            "raw_value": before,
            "cleaned_value": _dec(after) if isinstance(after, decimal.Decimal) else after,
            "reason": reason,
            "rule_source": rule,
        })

    def _meta(self, column):
        return self.dictionary.get(column, {})

    def _declared_sentinels(self, column):
        meta = self._meta(column)
        raw = meta.get("sentinels")
        if raw is None:
            return None
        if isinstance(raw, (list, tuple, set)):
            return {str(v).strip().lower() for v in raw}
        if isinstance(raw, dict):
            return {str(k).strip().lower() for k in raw.keys()}
        return {str(raw).strip().lower()}

    # -- type inference --------------------------------------------------
    def _infer_kind(self, column, values):
        meta = self._meta(column)
        declared = meta.get("type")
        if isinstance(declared, str):
            if _DATE_HINT.search(declared):
                return "date"
            if _NUMERIC_HINT.search(declared):
                return "number"
            if declared.strip().lower() in ("string", "text", "category", "str", "字符", "文本"):
                return "text"
        if meta.get("min") is not None or meta.get("max") is not None:
            return "number"
        total = 0
        numeric_ok = 0
        date_ok = 0
        for cell in values:
            text = cell[1] if isinstance(cell, tuple) else cell
            if text is None or str(text).strip() == "":
                continue
            total += 1
            num, _ = parsing.parse_number(text)
            if num is not None:
                numeric_ok += 1
                continue
            if parsing.parse_date(str(text))[0] is not None:
                date_ok += 1
        if total == 0:
            return "empty"
        if numeric_ok / total >= 0.6:
            return "number"
        if date_ok / total >= 0.6:
            return "date"
        return "text"

    # -- the pass --------------------------------------------------------
    def run(self):
        if not self.rows:
            self.warnings.append("empty_table: no records found in the case payload")
            self.field_stats = {}
            return self

        prepared = self._stage_text()
        for column in self.columns:
            self._process_column(column, prepared[column])
        self._deduplicate()
        self._verify_consistency()
        return self

    def _stage_text(self):
        """Repair encoding/whitespace once per cell and keep the raw token."""
        prepared = {c: [] for c in self.columns}
        for i, row in enumerate(self.rows):
            for column in self.columns:
                raw = row.get(column)
                text, notes = parsing.repair_text(raw)
                if isinstance(text, str):
                    text, ws_notes = parsing.normalize_whitespace(text)
                    notes = list(notes) + list(ws_notes)
                if "mojibake_repaired" in notes:
                    self._issue(type=ISSUE["encoding"], column=column, row_index=i,
                                raw_value=raw, action="decoded_utf8_from_latin1",
                                severity="warning", rule_source="encoding")
                    self._change(i, column, raw, text, "mojibake_repaired", "encoding")
                if any(n in notes for n in ("whitespace_trimmed", "nonbreaking_space_removed",
                                            "invisible_char_removed")):
                    if text != raw:
                        self._issue(type=ISSUE["whitespace"], column=column, row_index=i,
                                    raw_value=raw, action="normalized",
                                    severity="info", rule_source="whitespace")
                prepared[column].append((raw, text))
        return prepared

    def _process_column(self, column, cells):
        meta = self._meta(column)
        if not meta:
            self._issue(type=ISSUE["no_dictionary"], column=column, row_index=None,
                        raw_value=None, action="inferred_from_data",
                        severity="info", rule_source="inference")
        raws = [raw for raw, _text in cells]
        kind = self._infer_kind(column, cells)
        target_unit = meta.get("unit")
        date_order = parsing.detect_numeric_date_order(
            [text for _raw, text in cells if isinstance(text, str)])
        declared_sentinels = self._declared_sentinels(column)
        # A whole-column pre-scan is required before any per-cell verdict: a value
        # can only be judged against the scale of the column it belongs to, not
        # against the cells that happened to be processed before it.
        prescan = self._prescan(cells, declared_sentinels) if kind == "number" else []

        stats = {
            "column": column,
            "kind": kind,
            "declared_unit": target_unit,
            "total": len(cells),
            "present": 0,
            "missing": 0,
            "missing_by_reason": {},
            "converted": 0,
            "outliers_flagged": 0,
            "invalid_range": 0,
            "unparseable": 0,
            "distinct_values": None,
            "min": None,
            "max": None,
            "median": None,
        }

        cleaned = []
        numeric_values = []
        pending = []
        for i, (raw, text) in enumerate(cells):
            result = {"column": column, "row_index": i, "kind": kind,
                      "status": "ok", "raw": raw, "value": None,
                      "reason": None}

            is_missing, reason, detail = parsing.classify_missing(text, declared_sentinels)
            if is_missing:
                key = {"not_detected": ISSUE["not_detected"], "below_lod": ISSUE["below_lod"],
                       "entry_missing": ISSUE["entry_missing"],
                       "invalid_sentinel": ISSUE["sentinel"]}.get(reason, ISSUE["entry_missing"])
                result.update(status="missing", reason=reason,
                              issue=key, detail=detail)
                stats["missing"] += 1
                stats["missing_by_reason"][reason] = stats["missing_by_reason"].get(reason, 0) + 1
                self._issue(type=key, column=column, row_index=i, raw_value=raw,
                            action="retained_as_missing", severity="warning",
                            rule_source="dictionary" if meta else "default_vocabulary",
                            detail=detail)
                cleaned.append(result)
                continue

            stats["present"] += 1

            if kind == "number":
                self._clean_number(column, i, raw, text, meta, target_unit, stats,
                                   result, numeric_values, prescan)
            elif kind == "date":
                iso, note = parsing.parse_date(text, date_order)
                if iso is None:
                    result.update(status="invalid", reason="unparsed_date",
                                  issue=ISSUE["date_bad"], value=None)
                    stats["unparseable"] += 1
                    self._issue(type=ISSUE["date_bad"], column=column, row_index=i,
                                raw_value=raw, action="retained_as_missing",
                                severity="warning", rule_source="date_parser")
                else:
                    result["value"] = iso
                    if str(text).strip() != iso:
                        self._change(i, column, raw, iso, "date_normalized", "date_parser")
                        self._issue(type=ISSUE["date"], column=column, row_index=i,
                                    raw_value=raw, action="normalized_to_iso8601",
                                    severity="info", rule_source="date_parser",
                                    detail=note)
            else:
                value = text
                if isinstance(raw, str) and text != raw:
                    self._change(i, column, raw, text, "text_normalized", "encoding")
                result["value"] = value
            cleaned.append(result)

        if kind == "number":
            self._flag_statistical_outliers(column, cleaned, numeric_values, stats)
            vals = [c["value"] for c in cleaned
                    if c["status"] == "ok" and isinstance(c["value"], (int, float))
                    and not isinstance(c["value"], bool)]
            decimals = [decimal.Decimal(repr(v)) for v in vals]
            stats["min"] = min(vals) if vals else None
            stats["max"] = max(vals) if vals else None
            med = parsing.median(decimals)
            stats["median"] = _dec(med) if med is not None else None
            stats["distinct_values"] = len(set(vals))
        else:
            values = [c["value"] for c in cleaned if c["status"] == "ok" and c["value"] is not None]
            stats["distinct_values"] = len(set(values))
            if values and all(isinstance(v, str) for v in values):
                stats["min"] = min(values)
                stats["max"] = max(values)

        self.field_stats[column] = stats
        if stats.get("unit_absent"):
            self._issue(type=ISSUE["unit_missing"], column=column, row_index=None,
                        raw_value=None, action="assumed_declared_unit",
                        severity="info", rule_source="dictionary",
                        detail="%d cells carry no unit token; declared unit %r applied to all"
                               % (stats["unit_absent"], target_unit))
        self._column_cells = getattr(self, "_column_cells", {})
        self._column_cells[column] = cleaned
        self._pending_kind = getattr(self, "_pending_kind", {})
        self._pending_kind[column] = kind

    def _prescan(self, cells, declared_sentinels):
        """Parsed numeric values of the whole column, bounds ignored."""
        values = []
        for _raw, text in cells:
            is_missing, _reason, _detail = parsing.classify_missing(text, declared_sentinels)
            if is_missing:
                continue
            number_part, unit_part = parsing.split_value_unit(text)
            value, _info = parsing.parse_number(number_part if unit_part else text)
            if value is not None and value > 0:
                values.append(value)
        return values

    def _clean_number(self, column, i, raw, text, meta, target_unit, stats, result,
                      numeric_values, prescan):
        number_part, unit_part = parsing.split_value_unit(text)
        value, info = parsing.parse_number(number_part if unit_part else text)
        if unit_part is None and isinstance(text, str):
            value, info = parsing.parse_number(text)

        if value is None:
            result.update(status="invalid", reason="unparseable_number",
                          issue=ISSUE["unparseable"], value=None)
            stats["unparseable"] += 1
            self._issue(type=ISSUE["unparseable"], column=column, row_index=i,
                        raw_value=raw, action="retained_as_missing",
                        severity="warning", rule_source="number_parser")
            return

        if info.get("operator"):
            result["censoring"] = info["operator"]
            self._issue(type=ISSUE["censored"], column=column, row_index=i, raw_value=raw,
                        action="recorded_censoring", severity="info",
                        rule_source="number_parser", detail=info["operator"])
        if info.get("approx"):
            self._issue(type=ISSUE["approx"], column=column, row_index=i, raw_value=raw,
                        action="recorded_approximation", severity="info",
                        rule_source="number_parser")
        for note in info.get("notes", []):
            if note in ("decimal_comma", "space_thousands_sep", "scientific_notation",
                        "accounting_negative", "censored_operator", "approx_prefix"):
                self._issue(type=ISSUE["number_format"], column=column, row_index=i,
                            raw_value=raw, action="parse_repaired", severity="info",
                            rule_source="number_parser", detail=note)

        unit_note = None
        if unit_part:
            from_u = unit_part
            to_u = target_unit or unit_part
            converted, unit_note = parsing.convert_unit(value, from_u, to_u)
            if converted is None:
                if unit_note == "dimension_mismatch" or str(unit_note).startswith("dimension_mismatch"):
                    self._issue(type=ISSUE["unit_unknown"], column=column, row_index=i,
                                raw_value=raw, action="unit_kept_raw_value_flagged",
                                severity="warning", rule_source="dictionary",
                                detail="cell unit %r is not the dimension of declared %r"
                                       % (from_u, to_u))
                else:
                    self._issue(type=ISSUE["unit_unknown"], column=column, row_index=i,
                                raw_value=raw, action="unit_kept_value_unconverted",
                                severity="warning", rule_source="unit_table",
                                detail=str(unit_note))
            else:
                value = converted
                stats["converted"] += 1
                if str(unit_note) == "converted":
                    self._issue(type=ISSUE["units"], column=column, row_index=i,
                                raw_value=raw, action="converted",
                                severity="info", rule_source="dictionary",
                                detail="%s -> %s" % (from_u, to_u))
                    self._change(i, column, raw, value, "unit_conversion",
                                 "dictionary.unit")
        elif target_unit:
            stats["unit_absent"] = stats.get("unit_absent", 0) + 1

        lo, hi = self._bounds(meta)
        if lo is not None and value < lo:
            self._range_violation(column, i, raw, value, "below", lo, stats, result, meta,
                                  prescan)
            return
        if hi is not None and value > hi:
            self._range_violation(column, i, raw, value, "above", hi, stats, result, meta,
                                  prescan)
            return

        result["value"] = _dec(value)
        numeric_values.append(value)

    def _range_violation(self, column, i, raw, value, side, bound, stats, result, meta,
                         prescan):
        stats["invalid_range"] += 1
        detail = "%s is %s the declared %s %s" % (
            _dec(value), "below" if side == "below" else "above",
            "min" if side == "below" else "max", bound)

        # A bound violation can be a genuine extreme or a unit/transcription error.
        # Look for a power-of-ten rescaling that lands inside the range the rest of
        # the column actually occupies; record it, never apply it.
        others = [v for v in prescan if v != value]
        candidate = None
        if others:
            low_obs, high_obs = min(others), max(others)
            med = parsing.median(others)
            for power in range(1, 7):
                scale = decimal.Decimal(10) ** power
                for factor, shifted in ((scale, value / scale),
                                        (decimal.Decimal(1) / scale, value * scale)):
                    if shifted <= 0:
                        continue
                    if low_obs * decimal.Decimal("0.5") <= shifted <= high_obs * decimal.Decimal(2):
                        candidate = shifted
                        result["suspected_unit_error"] = {
                            "factor": _dec(factor),
                            "candidate_value": _dec(shifted),
                            "applied": False,
                        }
                        detail += ("; rescaling by %s would place it inside the range the "
                                   "rest of the column occupies (%s..%s, median %s), the "
                                   "signature of a unit transcription error. Candidate %s %s "
                                   "is recorded but NOT applied."
                                   % (_dec(factor), _dec(low_obs), _dec(high_obs), _dec(med),
                                      _dec(shifted), meta.get("unit") or "declared unit"))
                        break
                if candidate is not None:
                    break

        self._issue(type=ISSUE["unit_error"] if candidate is not None else ISSUE["physical"],
                    column=column, row_index=i, raw_value=raw,
                    action="retained_as_missing", severity="error",
                    rule_source="dictionary.%s" % ("min" if side == "below" else "max"),
                    detail=detail)
        result.update(status="invalid", reason="out_of_physical_range",
                      issue=ISSUE["physical"], value=None, detail=detail)

    def _bounds(self, meta):
        lo, hi = meta.get("min"), meta.get("max")
        try:
            lo = decimal.Decimal(str(lo)) if lo is not None else None
        except (decimal.InvalidOperation, ValueError):
            lo = None
        try:
            hi = decimal.Decimal(str(hi)) if hi is not None else None
        except (decimal.InvalidOperation, ValueError):
            hi = None
        return lo, hi

    def _flag_statistical_outliers(self, column, cells, numeric_values, stats):
        if len(numeric_values) < 4:
            return
        low, high = parsing.tukey_fences(numeric_values)
        if low is None:
            return
        med = parsing.median(numeric_values)
        for cell in cells:
            value = cell.get("value")
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            dec = decimal.Decimal(repr(value))
            if dec < low or dec > high:
                stats["outliers_flagged"] += 1
                cell["outlier"] = True
                detail = "outside Tukey fences"
                if med and med != 0:
                    ratio = (dec / med).copy_abs()
                    if ratio > decimal.Decimal("100") or ratio < decimal.Decimal("0.01"):
                        detail += "; ~%sx median, consistent with a unit or transcription error" % (
                            "{:.3g}".format(float(ratio)))
                        cell["unit_error_suspected"] = True
                self._issue(type=ISSUE["outlier"], column=column, row_index=cell["row_index"],
                            raw_value=cell["raw"], action="kept_and_flagged",
                            severity="warning", rule_source="tukey_1.5iqr",
                            detail=detail)

    # -- duplicates ------------------------------------------------------
    def _duplicate_keys(self):
        declared = [c for c, m in self.dictionary.items() if m.get("primary_key")]
        if declared:
            return declared, "dictionary.primary_key"
        named = [c for c in self.columns if _KEY_NAME.search(str(c))]
        if named:
            return named, "key_name_pattern"
        return list(self.columns), "full_row"

    def _deduplicate(self):
        keys, source = self._duplicate_keys()
        keys = [k for k in keys if k in self.columns]
        if not keys:
            self.dedup = {"keys": [], "groups": 0, "removed": 0, "basis": "none"}
            return

        best = {}
        order = []
        for i, row in enumerate(self.rows):
            signature = tuple(_norm_key(row.get(k)) for k in keys)
            if signature not in best:
                best[signature] = []
                order.append(signature)
            best[signature].append(i)

        groups = []
        removed = set()
        for signature in order:
            indices = best[signature]
            if len(indices) < 2:
                continue
            def richness(idx):
                filled = sum(1 for c in self.columns
                             if self._column_cells[c][idx]["status"] == "ok")
                return (-filled, idx)
            ranked = sorted(indices, key=richness)
            keep = ranked[0]
            groups.append({
                "key": dict(zip(keys, signature)),
                "key_raw": {k: self.rows[keep].get(k) for k in keys},
                "members": indices,
                "kept": keep,
                "removed": ranked[1:],
                "basis": "most complete record, then earliest row",
            })
            for idx in ranked[1:]:
                removed.add(idx)
            self._issue(type=ISSUE["duplicate"], column=",".join(keys),
                        row_index=keep, raw_value=dict(zip(keys, signature)),
                        action="merged_group", severity="warning",
                        rule_source=source,
                        detail="%d records share this key; kept row %d" % (len(indices), keep))

        self.dedup = {"keys": keys, "groups": len(groups), "removed": len(removed),
                      "basis": source, "detail": groups}
        for idx in sorted(removed):
            self.excluded_rows.append({
                "row_index": idx,
                "reason": "duplicate_record",
                "kept_row_index": [g["kept"] for g in groups if idx in g["removed"]][0],
                "row": self.rows[idx],
            })

    # -- assemble --------------------------------------------------------
    def _verify_consistency(self):
        """Recompute every reported number from the emitted table."""
        checks = []
        for column, stats in self.field_stats.items():
            cells = self._column_cells[column]
            # present = every cell not classified missing, whether or not it survived validation
            recomputed_present = sum(1 for c in cells if c["status"] in ("ok", "invalid"))
            checks.append({
                "check": "present_count:%s" % column,
                "reported": stats["present"],
                "recomputed": recomputed_present,
                "pass": stats["present"] == recomputed_present,
            })
            recomputed_missing = sum(1 for c in cells if c["status"] == "missing")
            reported_missing = sum(stats["missing_by_reason"].values())
            checks.append({
                "check": "missing_count:%s" % column,
                "reported": reported_missing,
                "recomputed": recomputed_missing,
                "pass": reported_missing == recomputed_missing,
            })
            valid_reported = stats["present"] - stats["invalid_range"] - stats["unparseable"]
            valid_recomputed = sum(1 for c in cells if c["status"] == "ok")
            checks.append({
                "check": "valid_count:%s" % column,
                "reported": valid_reported,
                "recomputed": valid_recomputed,
                "pass": valid_reported == valid_recomputed,
            })
        rows_out = len(self._assemble())
        expected_rows = len(self.rows) - (self.dedup["removed"] if hasattr(self, "dedup") else 0)
        checks.append({
            "check": "row_count",
            "reported": expected_rows,
            "recomputed": rows_out,
            "pass": expected_rows == rows_out,
        })
        self.self_check = {
            "all_passed": all(c["pass"] for c in checks),
            "checks": checks,
        }

    def _assemble(self):
        """Emit cleaned rows: values from the audit records, duplicates dropped."""
        removed = set()
        if hasattr(self, "dedup"):
            for group in self.dedup.get("detail", []):
                removed.update(group["removed"])
        out = []
        for i, row in enumerate(self.rows):
            if i in removed:
                continue
            clean = {}
            for column in self.columns:
                cell = self._column_cells[column][i]
                clean[column] = cell.get("value")
            out.append(clean)
        self.cleaned_rows = out
        return out

    # -- report ----------------------------------------------------------
    def report(self):
        cleaned = self._assemble()
        n_rows_in = len(self.rows)
        n_rows_out = len(cleaned)
        totals = {
            "rows_in": n_rows_in,
            "rows_out": n_rows_out,
            "rows_excluded": len(self.excluded_rows),
            "columns_in": len(self.columns),
            "cells": n_rows_in * max(len(self.columns), 1),
            "cells_missing": sum(s["missing"] for s in self.field_stats.values()),
            "cells_invalid": sum(s["invalid_range"] + s["unparseable"]
                                 for s in self.field_stats.values()),
            "cells_converted": sum(s["converted"] for s in self.field_stats.values()),
            "cells_flagged_outlier": sum(s["outliers_flagged"] for s in self.field_stats.values()),
            "issues": len(self.issues),
            "changes": len(self.changes),
        }
        totals["missing_rate"] = round(
            totals["cells_missing"] / totals["cells"], 6) if totals["cells"] else 0.0

        by_type = {}
        for issue in self.issues:
            by_type[issue["type"]] = by_type.get(issue["type"], 0) + 1

        return {
            "schema_version": "research-cleaning-report/v1",
            "generated_by": {"skill": "research-data-cleaning", "version": VERSION,
                             "runtime": "python-stdlib"},
            "case_id": self.case.case_id,
            "input": {
                "path": os.path.abspath(self.case.path),
                "sha256": _sha256(self.case.path),
                "table_path": self.case.primary["path"] if self.case.primary else None,
                "discovery": self.case.provenance,
            },
            "totals": totals,
            "issues_by_type": dict(sorted(by_type.items())),
            "fields": self.field_stats,
            "duplicates": {k: v for k, v in getattr(self, "dedup", {}).items() if k != "detail"},
            "duplicate_groups": getattr(self, "dedup", {}).get("detail", []),
            "excluded_rows": self.excluded_rows,
            "self_check": self.self_check,
            "warnings": self.warnings,
            "cleaned_rows": cleaned,
            "issues": self.issues,
            "changes": self.changes,
            "workorder": self.case.workorder,
        }

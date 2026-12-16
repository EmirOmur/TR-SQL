"""Execution-result comparison.

Documented policy (used for the primary EX metric):
* Results are compared as multisets of rows (duplicate multiplicity preserved), unless the gold
  query has a top-level ORDER BY, in which case row order must match exactly.
* Column count must match. Column order must match by default (`allow_column_permutation=False`).
  With `allow_column_permutation=True` a permutation of predicted columns (<= 6 columns) is accepted,
  mirroring the Spider test-suite evaluator; this is reported as a secondary metric.
* Numeric values: integers and integral floats are equal (3 == 3.0); non-integral floats are
  compared after rounding to `float_digits` decimals.
* Text is compared EXACTLY: no lowercasing, no transliteration, no Unicode normalization,
  because those would hide the Turkish-specific errors this benchmark measures.
* NULL equals NULL only.
"""
from __future__ import annotations

import itertools
import re
from collections import Counter
from dataclasses import dataclass


@dataclass
class Comparison:
    match: bool
    reason: str
    ordered: bool


def canonical_value(v, float_digits: int = 6):
    if v is None:
        return ("null",)
    if isinstance(v, bool):
        return ("num", int(v))
    if isinstance(v, int):
        return ("num", v)
    if isinstance(v, float):
        if v != v:
            return ("nan",)
        if v.is_integer() and abs(v) < 2 ** 63:
            return ("num", int(v))
        return ("num", round(v, float_digits))
    if isinstance(v, bytes):
        return ("bytes", v)
    return ("text", str(v))


def canonical_rows(rows, float_digits: int = 6) -> list[tuple]:
    return [tuple(canonical_value(v, float_digits) for v in r) for r in rows]


def _strip_strings_and_parens(sql: str) -> str:
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    sql = re.sub(r'"(?:[^"]|"")*"', '""', sql)
    # remove parenthesised sub-expressions iteratively (subqueries' ORDER BY is not top-level)
    prev = None
    while prev != sql:
        prev = sql
        sql = re.sub(r"\([^()]*\)", "()", sql)
    return sql


def requires_order(gold_sql: str) -> bool:
    """True when the gold query has a top-level ORDER BY in its final SELECT."""
    flat = _strip_strings_and_parens(gold_sql)
    return re.search(r"\border\s+by\b", flat, re.I) is not None


def compare_results(gold_rows, pred_rows, ordered: bool, float_digits: int = 6,
                    allow_column_permutation: bool = False,
                    gold_ncols: int | None = None, pred_ncols: int | None = None) -> Comparison:
    g = canonical_rows(gold_rows, float_digits)
    p = canonical_rows(pred_rows, float_digits)
    if gold_ncols is not None and pred_ncols is not None and gold_ncols != pred_ncols:
        return Comparison(False, "column_count_mismatch", ordered)
    if not g and not p:
        return Comparison(True, "both_empty", ordered)
    if len(g) != len(p):
        return Comparison(False, "row_count_mismatch", ordered)
    g_cols = len(g[0]) if g else 0
    p_cols = len(p[0]) if p else 0
    if g_cols != p_cols:
        return Comparison(False, "column_count_mismatch", ordered)

    def same(pp):
        return pp == g if ordered else Counter(pp) == Counter(g)

    if same(p):
        return Comparison(True, "match", ordered)
    if allow_column_permutation and 1 < p_cols <= 6:
        for perm in itertools.permutations(range(p_cols)):
            if list(perm) == list(range(p_cols)):
                continue
            if same([tuple(r[i] for i in perm) for r in p]):
                return Comparison(True, "match_column_permutation", ordered)
    if not ordered or Counter(p) != Counter(g):
        return Comparison(False, "value_mismatch", ordered)
    return Comparison(False, "order_mismatch", ordered)


def preview(rows, columns=None, max_rows: int = 5, max_chars: int = 400) -> str:
    out = []
    if columns:
        out.append(" | ".join(map(str, columns)))
    for r in rows[:max_rows]:
        out.append(" | ".join("NULL" if v is None else str(v) for v in r))
    if len(rows) > max_rows:
        out.append(f"... (+{len(rows) - max_rows} rows)")
    s = "\n".join(out)
    return s if len(s) <= max_chars else s[:max_chars] + "..."

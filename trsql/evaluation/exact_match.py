"""Exact-match metrics. Three clearly separated metrics:

* spider_official_em  - official Spider component-matching evaluator (evaluation/official).
                        Literal values are IGNORED (DISABLE_VALUE=True in the official script),
                        DISTINCT is ignored (DISABLE_DISTINCT=True), table aliases are resolved,
                        foreign-key-equivalent columns unified via tables.json, and conditions /
                        select items are compared as sets (commutative). If the PREDICTED SQL cannot be
                        parsed, the official policy counts it as a mismatch (we additionally record the
                        parse failure). If the GOLD SQL cannot be parsed, the metric is None.
* native_structural_em - sqlglot-based structural match for Native-200 (Turkish identifiers):
                        table aliases replaced by table names, unqualified columns resolved via the
                        schema, AND-conjuncts sorted, identifiers case-normalised. Two variants:
                        with literal values (`native_structural_em`) and values masked
                        (`native_structural_em_novalue`). Self-joins of the same table may collapse.
* raw_string_match    - whitespace-collapsed, trailing-semicolon-stripped string equality.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from functools import lru_cache

from trsql import ROOT

_OFFICIAL_DIR = ROOT / "evaluation" / "official"


@lru_cache(maxsize=1)
def load_official():
    """Load evaluation/official/{evaluation,process_sql}.py under unique module names."""
    if str(_OFFICIAL_DIR) not in sys.path:
        sys.path.insert(0, str(_OFFICIAL_DIR))
    import process_sql  # type: ignore  # noqa: E402
    spec = importlib.util.spec_from_file_location("spider_official_evaluation", _OFFICIAL_DIR / "evaluation.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, process_sql


@lru_cache(maxsize=4)
def _kmaps(tables_json: str) -> dict:
    mod, _ = load_official()
    return mod.build_foreign_key_map_from_json(tables_json)


def _official_schema(schema) -> dict:
    return {t.name.lower(): [c.name.lower() for c in t.columns] for t in schema.tables}


_EMPTY_SQL = {"except": None, "from": {"conds": [], "table_units": []}, "groupBy": [], "having": [],
              "intersect": None, "limit": None, "orderBy": [], "select": [False, []], "union": None,
              "where": []}


def spider_official_em(gold_sql: str, pred_sql: str, schema, db_id: str, tables_json: str) -> dict:
    mod, process_sql = load_official()
    sch = process_sql.Schema(_official_schema(schema))
    try:
        g = process_sql.get_sql(sch, gold_sql)
    except Exception as e:  # noqa: BLE001
        return {"em": None, "error": f"gold_unparseable: {type(e).__name__}"}
    pred_error = None
    try:
        p = process_sql.get_sql(sch, pred_sql)
    except Exception as e:  # noqa: BLE001
        p = _copy_empty()
        pred_error = f"pred_unparseable: {type(e).__name__}"
    kmaps = _kmaps(tables_json)
    if db_id not in kmaps:
        return {"em": None, "error": f"db {db_id} not in tables.json"}
    kmap = kmaps[db_id]
    try:
        g_valid = mod.build_valid_col_units(g["from"]["table_units"], sch)
        g = mod.rebuild_sql_col(g_valid, mod.rebuild_sql_val(g), kmap)
        p_valid = mod.build_valid_col_units(p["from"]["table_units"], sch)
        p = mod.rebuild_sql_col(p_valid, mod.rebuild_sql_val(p), kmap)
        em = bool(mod.Evaluator().eval_exact_match(p, g))
    except Exception as e:  # noqa: BLE001
        return {"em": None, "error": f"evaluator_error: {type(e).__name__}: {str(e)[:100]}"}
    return {"em": em, "error": pred_error}


def _copy_empty():
    import copy
    return copy.deepcopy(_EMPTY_SQL)


def raw_string_match(gold_sql: str, pred_sql: str) -> bool:
    def norm(s):
        return re.sub(r"\s+", " ", (s or "").strip().rstrip(";").strip())
    return norm(gold_sql) == norm(pred_sql)


def _canonical(sql: str, schema_cols: dict[str, set[str]], mask_values: bool) -> str:
    import sqlglot
    from sqlglot import exp

    tree = sqlglot.parse_one(sql, read="sqlite")
    # map alias -> real table name per SELECT scope (approximation: global map)
    alias_map = {}
    for t in tree.find_all(exp.Table):
        real = t.name.lower()
        alias_map[(t.alias_or_name or real).lower()] = real
    for t in list(tree.find_all(exp.Table)):
        t.set("alias", None)
    for c in list(tree.find_all(exp.Column)):
        col = c.name.lower()
        tbl = (c.table or "").lower()
        if tbl:
            c.set("table", exp.to_identifier(alias_map.get(tbl, tbl)))
        else:
            # resolve unqualified columns using the tables in the nearest SELECT
            sel = c.find_ancestor(exp.Select)
            tables = [t.name.lower() for t in sel.find_all(exp.Table)] if sel else []
            owners = [t for t in tables if col in schema_cols.get(t, set())]
            if len(set(owners)) == 1:
                c.set("table", exp.to_identifier(owners[0]))
    if mask_values:
        for lit in list(tree.find_all(exp.Literal)):
            lit.replace(exp.Literal.string("?"))

    def sort_and(node):
        if isinstance(node, exp.And):
            parts = list(node.flatten())
            parts = sorted(parts, key=lambda x: x.sql(dialect="sqlite"))
            return exp.and_(*parts)
        return node

    tree = tree.transform(sort_and)
    out = tree.sql(dialect="sqlite", normalize=True)
    return re.sub(r"\s+", " ", out).strip()


def native_structural_em(gold_sql: str, pred_sql: str, schema) -> dict:
    schema_cols = {t.name.lower(): {c.name.lower() for c in t.columns} for t in schema.tables}
    try:
        g_v = _canonical(gold_sql, schema_cols, False)
        g_n = _canonical(gold_sql, schema_cols, True)
    except Exception as e:  # noqa: BLE001
        return {"em": None, "em_novalue": None, "error": f"gold_unparseable: {type(e).__name__}"}
    try:
        p_v = _canonical(pred_sql, schema_cols, False)
        p_n = _canonical(pred_sql, schema_cols, True)
    except Exception as e:  # noqa: BLE001
        return {"em": False, "em_novalue": False, "error": f"pred_unparseable: {type(e).__name__}"}
    return {"em": g_v == p_v, "em_novalue": g_n == p_n, "error": None}

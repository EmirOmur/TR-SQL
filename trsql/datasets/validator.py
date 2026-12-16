"""Gold SQL validation against the SQLite databases.

Execution success does NOT prove semantic correctness; empty results are flagged for human
inspection, never auto-rejected. Human verification is tracked separately (review queue).
"""
from __future__ import annotations

import re
import sqlite3
from collections import Counter
from pathlib import Path

from trsql.database.comparator import preview
from trsql.database.executor import SUCCESS, SafeExecutor
from trsql.datasets.registry import db_path, load_dataset, load_manifest
from trsql.utils.config import resolve_path
from trsql.utils.io import write_csv, write_json
from trsql.utils.repro import now_iso

LARGE_RESULT_ROWS = 1000

_COUNT_Q = re.compile(r"\b(how many|number of|count)\b|\bkaç\b|\bsayısı\b|\bsayısını\b", re.I)
_ORDER_Q = re.compile(r"\b(order|sort|descending|ascending)\b|sırala|azalan|artan", re.I)


def check_db_readable(path: Path) -> tuple[bool, str | None]:
    if not path.is_file():
        return False, "missing"
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            con.execute("SELECT count(*) FROM sqlite_master").fetchone()
        finally:
            con.close()
        return True, None
    except sqlite3.Error as e:
        return False, f"invalid_sqlite: {e}"


def static_sql_parse(sql: str) -> dict:
    """Parse with sqlglot (sqlite dialect) - used when the database is unavailable."""
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(sql, read="sqlite")
        tables = sorted({t.name for t in tree.find_all(exp.Table)})
        return {"parse_ok": True, "tables": tables}
    except Exception as e:  # noqa: BLE001
        return {"parse_ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}


def mismatch_heuristics(record: dict, sql: str) -> list[str]:
    flags = []
    q = " ".join(filter(None, [record.get("question_en"), record.get("question_tr")]))
    s = sql.lower()
    if _COUNT_Q.search(q) and "count(" not in s.replace(" ", "") and "sum(" not in s.replace(" ", ""):
        flags.append("question_asks_count_but_sql_has_no_count_or_sum")
    if _ORDER_Q.search(q) and "order by" not in re.sub(r"\s+", " ", s):
        flags.append("question_mentions_ordering_but_sql_has_no_order_by")
    return flags


def validate(cfg: dict, datasets: list[str]) -> dict:
    ev = cfg["evaluation"]
    executor = SafeExecutor(timeout_s=ev["timeout_seconds"], max_rows=ev["max_result_rows"], isolation="inprocess")
    rows, review_queue = [], []
    db_status: dict[str, dict] = {}
    for ds in datasets:
        for r in load_dataset(cfg, ds):
            p = db_path(cfg, ds, r["db_id"])
            key = f"{ds}:{r['db_id']}"
            if key not in db_status:
                ok, err = check_db_readable(p)
                db_status[key] = {"dataset": ds, "db_id": r["db_id"], "path": str(p.relative_to(resolve_path("."))),
                                  "exists": p.is_file(), "readable": ok, "error": err}
            row = {"id": r["id"], "dataset": ds, "db_id": r["db_id"], "difficulty": r["difficulty"],
                   "source_category": r["source_category"], "gold_sql": r["gold_sql"]}
            flags = []
            if not db_status[key]["readable"]:
                status = "DATABASE_MISSING" if not db_status[key]["exists"] else "INVALID_DATABASE"
                parse = static_sql_parse(r["gold_sql"] or "")
                row.update({"execution_status": status, "error_message": db_status[key]["error"],
                            "execution_time_ms": None, "row_count": None, "empty_result": None,
                            "static_parse_ok": parse["parse_ok"],
                            "static_tables": ",".join(parse.get("tables", [])),
                            "static_parse_error": parse.get("error")})
                result_preview = ""
            else:
                res = executor.execute(p, r["gold_sql"])
                row.update({"execution_status": res.status, "error_message": res.error_message,
                            "execution_time_ms": res.execution_time_ms, "row_count": res.row_count,
                            "empty_result": res.ok and res.row_count == 0,
                            "static_parse_ok": None, "static_tables": None, "static_parse_error": None})
                if res.ok and res.row_count == 0:
                    flags.append("empty_result_needs_inspection")
                if res.ok and res.row_count > LARGE_RESULT_ROWS:
                    flags.append(f"large_result_gt_{LARGE_RESULT_ROWS}")
                flags += [f"encoding:{w}" for w in res.warnings]
                result_preview = preview(res.rows, res.columns) if res.ok else ""
            flags += mismatch_heuristics(r, r["gold_sql"] or "")
            row["flags"] = ";".join(flags)
            row["gold_result_preview"] = result_preview
            rows.append(row)
            review_queue.append({
                "id": r["id"], "dataset": ds, "db_id": r["db_id"], "question_en": r.get("question_en"),
                "question_tr": r.get("question_tr"), "gold_sql": r["gold_sql"],
                "execution_status": row["execution_status"], "gold_result_preview": result_preview,
                "auto_flags": row["flags"],
                "current_verification_status": r["verification_status"],
                "translation_status": r.get("translation_status"),
                "review_status": "pending", "reviewer": "", "review_notes": "",
                "proposed_gold_sql_correction": "", "correction_reason": "",
            })
    reports = resolve_path(cfg["paths"]["reports_dir"])
    summary = {}
    for ds in datasets:
        ds_rows = [x for x in rows if x["dataset"] == ds]
        summary[ds] = {
            "n": len(ds_rows),
            "execution_status": dict(Counter(x["execution_status"] for x in ds_rows)),
            "empty_results": sum(1 for x in ds_rows if x["empty_result"]),
            "flags": dict(Counter(f for x in ds_rows for f in x["flags"].split(";") if f)),
            "static_parse_failures": sum(1 for x in ds_rows if x["static_parse_ok"] is False),
        }
    out = {"created": now_iso(), "dataset_version": load_manifest(cfg).get("dataset_version"),
           "databases": list(db_status.values()), "summary": summary, "items": rows,
           "note": "Execution success does not prove semantic correctness. Human review is tracked separately."}
    write_json(reports / "dataset_validation.json", out)
    cols = ["id", "dataset", "db_id", "difficulty", "source_category", "execution_status", "error_message",
            "execution_time_ms", "row_count", "empty_result", "flags", "static_parse_ok", "static_tables",
            "static_parse_error", "gold_sql"]
    write_csv(reports / "dataset_validation.csv", rows, cols)
    failures = [x for x in rows if x["execution_status"] != SUCCESS]
    write_csv(reports / "gold_sql_failures.csv", failures, cols)
    write_csv(reports / "human_review_queue.csv", review_queue)
    write_csv(reports / "missing_databases.csv", [d for d in db_status.values() if not d["readable"]])
    _write_stats_md(reports / "dataset_statistics.md", cfg, datasets, out)
    return out


def _write_stats_md(path: Path, cfg: dict, datasets: list[str], val: dict) -> None:
    manifest = load_manifest(cfg)
    L = ["# Dataset statistics", "", f"Generated: {val['created']}  ",
         f"Dataset version: `{val['dataset_version']}`", ""]
    for ds in datasets:
        info = manifest.get("datasets", {}).get(ds, {})
        d = info.get("distributions", {})
        s = val["summary"][ds]
        L += [f"## {ds}", "", f"Questions: {s['n']}", "", "| Field | Distribution |", "|---|---|",
              f"| Database | {d.get('db_id')} |", f"| Difficulty | {d.get('difficulty')} |",
              f"| Category | {d.get('source_category')} |",
              f"| Verification | {d.get('verification_status')} |",
              f"| Translation status | {d.get('translation_status')} |", "",
              "### Gold SQL execution", "", "| Status | Count |", "|---|---:|"]
        L += [f"| {k} | {v} |" for k, v in sorted(s["execution_status"].items())]
        L += ["", f"Empty gold results (flagged for inspection, not rejected): {s['empty_results']}  ",
              f"Static parse failures (DB unavailable, sqlglot): {s['static_parse_failures']}", "",
              "Automatic flags: " + (", ".join(f"{k}={v}" for k, v in sorted(s["flags"].items())) or "none"), ""]
        if d.get("tags"):
            L += ["Tags: " + ", ".join(f"{k} ({v})" for k, v in d["tags"].items()), ""]
    missing = [x for x in val["databases"] if not x["readable"]]
    L += ["## Databases", "", f"Referenced: {len(val['databases'])}; unavailable: {len(missing)}", ""]
    for x in missing:
        L.append(f"* **{x['dataset']} / {x['db_id']}** — expected at `{x['path']}` ({x['error']})")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")

"""Fidelity check for reconstructed native databases.

The authoring workbook (data/turkish/sorular (4).xlsx) records, for every native
question, a hint query (`plan_ipucu_sql`) and the result that query returned on
the ORIGINAL databases at authoring time (`plan_veri`: "N satır. header\\nrow\\n...
(+k satır daha)").  Re-running every hint query on a reconstructed database and
comparing against `plan_veri` measures how faithfully the reconstruction
reproduces the original data, item by item.  It also executes every gold SQL.

Nothing here alters questions, gold SQL or data; it only reads.

Usage:
  python scripts/check_native_fidelity.py [--db-dir databases/native] [--db izmir_ulasim]
         [--out results/native_db_fidelity.csv] [--show-diff]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "data" / "processed" / "native_200.jsonl"


def fmt(v):
    return "None" if v is None else str(v)


def norm_cell(s: str) -> str:
    s = s.strip()
    try:
        f = float(s)
        return f"{round(f, 3):.3f}"
    except ValueError:
        return s


def parse_plan_veri(text: str):
    """Returns (n_rows, header, shown_rows) from the workbook's plan_veri string."""
    lines = (text or "").split("\n")
    m = re.match(r"\s*(\d+) satır\.\s*(.*)", lines[0])
    if not m:
        return None, None, []
    n = int(m.group(1))
    header = m.group(2)
    rows = []
    for ln in lines[1:]:
        ln = re.sub(r"\s*\(\+\d+ satır daha\)\s*$", "", ln)
        if ln.strip() == "":
            continue
        rows.append([norm_cell(c) for c in ln.split("; ")])
    return n, header, rows


def run(conn, sql, limit=100000):
    cur = conn.execute(sql)
    return cur.fetchmany(limit)


def compare(expected_rows, n_expected, got):
    got_n = len(got)
    got_norm = [[norm_cell(fmt(c)) for c in r] for r in got]
    # shown rows are the first k rows of the original output; compare as a multiset
    # when the hint query has no ORDER BY tie-breaking guarantee.
    shown_ok = all(r in got_norm for r in expected_rows)
    exact_prefix = got_norm[: len(expected_rows)] == expected_rows
    return got_n == n_expected, shown_ok, exact_prefix, got_norm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-dir", default=str(ROOT / "databases" / "native"))
    ap.add_argument("--db", default=None)
    ap.add_argument("--out", default=str(ROOT / "results" / "native_db_fidelity.csv"))
    ap.add_argument("--show-diff", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    items = [json.loads(l) for l in open(NATIVE, encoding="utf-8")]
    out_rows = []
    summ = {}
    for it in items:
        db = it["db_id"]
        if a.db and db != a.db:
            continue
        path = Path(a.db_dir) / db / f"{db}.sqlite"
        rec = {"id": it["id"], "db_id": db}
        s = summ.setdefault(db, {"items": 0, "gold_ok": 0, "hint_rowcount_ok": 0, "hint_shown_rows_ok": 0, "hint_full_match": 0})
        s["items"] += 1
        if not path.exists():
            rec["status"] = "DB_MISSING"
            out_rows.append(rec)
            continue
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            g = run(conn, it["gold_sql"])
            rec["gold_status"] = "OK"
            rec["gold_rows"] = len(g)
            rec["gold_empty"] = len(g) == 0
            s["gold_ok"] += 1
        except Exception as e:  # noqa: BLE001
            rec["gold_status"] = f"ERROR: {e}"
        m = it.get("authoring_metadata") or {}
        hint, pv = m.get("plan_ipucu_sql"), m.get("plan_veri")
        n_exp, header, shown = parse_plan_veri(pv)
        rec["expected_rows"] = n_exp
        try:
            h = run(conn, hint)
            cnt_ok, shown_ok, prefix_ok, got_norm = compare(shown, n_exp, h)
            rec.update(hint_rows=len(h), rowcount_ok=cnt_ok, shown_rows_ok=shown_ok, prefix_ok=prefix_ok)
            s["hint_rowcount_ok"] += cnt_ok
            s["hint_shown_rows_ok"] += shown_ok
            s["hint_full_match"] += cnt_ok and shown_ok
            if not (cnt_ok and shown_ok):
                rec["expected_shown"] = json.dumps(shown, ensure_ascii=False)
                rec["got_head"] = json.dumps(got_norm[:5], ensure_ascii=False)
                if a.show_diff:
                    print(f"{it['id']} rows exp={n_exp} got={len(h)} | exp={shown[:4]} | got={got_norm[:4]}")
        except Exception as e:  # noqa: BLE001
            rec["hint_status"] = f"ERROR: {e}"
            if a.show_diff:
                print(f"{it['id']} HINT ERROR {e}")
        conn.close()
        out_rows.append(rec)
    keys = sorted({k for r in out_rows for k in r}, key=lambda k: (k not in ("id", "db_id"), k))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(out_rows)
    print(json.dumps(summ, ensure_ascii=False, indent=1))
    with open(Path(a.out).with_suffix(".summary.json"), "w", encoding="utf-8") as f:
        json.dump(summ, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

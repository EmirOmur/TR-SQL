"""Record the human reviewer of the native benchmark (`dogrulayan`) consistently.

Per the project owner's statement (2026-12-15), all 200 native questions and their gold SQL were
reviewed by NAME. This script writes NAME into the `dogrulayan` column of the authoritative workbook
(data/turkish/sorular (4).xlsx, sheet `sorular`) and into `reviewer` / `verification_status` of
data/processed/native_200.jsonl. Questions, gold SQL, author (`yazan`) and every other cell are left
unchanged (verified cell by cell). Idempotent; a backup must exist in backups/ before running.

    python scripts/set_native_reviewer.py [--name "Muhammed Emir Ömür"]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
XLSX = ROOT / "data" / "turkish" / "sorular (4).xlsx"
JSONL = ROOT / "data" / "processed" / "native_200.jsonl"


def update_xlsx(name: str) -> str:
    wb = openpyxl.load_workbook(XLSX)
    ws = wb["sorular"]
    hdr = [c.value for c in ws[1]]
    col = hdr.index("dogrulayan") + 1
    before = {s: [list(r) for r in wb[s].iter_rows(values_only=True)] for s in wb.sheetnames}
    changed = 0
    for r in range(2, ws.max_row + 1):
        if ws.cell(r, 1).value is None:
            continue
        cur = ws.cell(r, col).value
        if cur not in (None, "", name):
            raise SystemExit(f"row {r}: dogrulayan already holds a different name {cur!r}; refusing to overwrite")
        if cur != name:
            ws.cell(r, col).value = name
            changed += 1
    try:
        wb.save(XLSX)
    except PermissionError:
        return "LOCKED: the workbook is open in Excel; close it and re-run this script"
    after = openpyxl.load_workbook(XLSX)
    for s in before:
        rows = [list(r) for r in after[s].iter_rows(values_only=True)]
        assert len(rows) == len(before[s]), s
        for i, (a, b) in enumerate(zip(before[s], rows)):
            for j, (x, y) in enumerate(zip(a, b)):
                if x != y and not (s == "sorular" and j == col - 1 and i > 0 and y == name):
                    raise SystemExit(f"unexpected change {s}!R{i + 1}C{j + 1}: {x!r} -> {y!r}")
    return f"updated {changed} rows (other cells verified unchanged)"


def update_jsonl(name: str, xlsx_written: bool) -> str:
    recs = [json.loads(l) for l in JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
    keep = [(r["id"], r["question_tr"], r["gold_sql"], r["source_metadata"].get("author")) for r in recs]
    for r in recs:
        r["reviewer"] = name
        r["verification_status"] = "human_verified"
    assert keep == [(r["id"], r["question_tr"], r["gold_sql"], r["source_metadata"].get("author")) for r in recs]
    # consistency with the loader (the source of truth for `trsql prepare`)
    from trsql.datasets.loader import load_native_workbook  # noqa: E402
    loaded, _ = load_native_workbook(XLSX, "sorular")
    if not xlsx_written:  # workbook still locked: compare against the loader output plus the pending column
        for x in loaded:
            x["reviewer"], x["verification_status"] = name, "human_verified"
    by_id = {x["id"]: x for x in loaded}
    for r in recs:
        x = by_id[r["id"]]
        for k in ("question_tr", "gold_sql", "db_id", "reviewer", "verification_status", "difficulty", "tags"):
            assert r[k] == x[k], (r["id"], k, r[k], x[k])
    JSONL.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    return f"{len(recs)} records: reviewer={name!r}, verification_status=human_verified (questions/SQL/author unchanged)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="Muhammed Emir Ömür")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    x = update_xlsx(a.name)
    print("xlsx :", x)
    print("jsonl:", update_jsonl(a.name, not x.startswith("LOCKED")))


if __name__ == "__main__":
    main()

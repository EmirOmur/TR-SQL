"""Human-review workbook for the native items whose authoring-time result is not reproduced.

Reads results/native_db_fidelity.csv (items failing the fidelity check), the processed native dataset
and the installed native databases (read-only), and writes reports/native_drift_review_19.xlsx with
the question, gold SQL, the authoring-time hint query and its recorded result, the current results of
the hint and gold queries, an explanation of the difference, and empty reviewer-approval fields.
Nothing in the dataset is changed.

    python scripts/make_drift_review.py
"""
from __future__ import annotations

import csv
import json
import sqlite3
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "native_drift_review_19_v2.xlsx"  # v1 (no decisions) kept as native_drift_review_19.xlsx
MAX_SHOW = 15

# Explanation of each difference, written after inspecting the authoring-time result (plan_veri) and
# the current results on the rebuilt database. "Gold answer changed?" compares what the GOLD query
# would plausibly have returned at authoring time with what it returns now.
EXPLAIN = {
    "tr_013": ("ID renumbering only",
               "Same result (8 lines). The announcement's id was 14 at authoring time and is 10 now, because "
               "announcement ids are assigned in source-file order and ESHOT republished the announcement list. "
               "The gold query returns a count, which is unaffected.", "No (count 8 both times)"),
    "tr_017": ("Announcement list republished",
               "ESHOT's announcement file changed: ids are renumbered and the set of announcements differs "
               "(the authoring-time top-5 had counts 20/17/16/8/…; now 20/16/8/8/…, the 17-line announcement is "
               "gone). The gold query lists every announcement with its line count, so its answer differs.", "Yes"),
    "tr_029": ("Value renamed in source -> empty gold result",
               "The announcement title used to contain 'KARAYA'; in the current source it is spelled 'KARYA' "
               "('KARYA DURAĞIMIZA ALTERNATİF GEÇİCİ DURAK TESİSİ'). The gold filter LIKE '%KARAYA%' now matches "
               "nothing, so gold returns 0 rows (16 at authoring time). The question text says 'Karaya'. "
               "Reviewer: decide whether to keep (empty gold), or exclude from the verified subset.", "Yes (now empty)"),
    "tr_032": ("Announcement list republished + gold/hint disagree",
               "Authoring time: line 34 was affected by 3 announcements. Now the hint (filter hat_no = 34) returns 2 "
               "different announcements, and the gold query (filter hat_adı = 'TINAZTEPE - LOZAN MEYDANI') returns "
               "2 other ones. So the gold query and the hint no longer select the same line: please check that "
               "the line named TINAZTEPE - LOZAN MEYDANI is the intended one.", "Yes"),
    "tr_036": ("Announcement list republished",
               "More announcements starting in December 2026 exist now: 39 distinct lines instead of 33.", "Yes"),
    "tr_039": ("Announcement list republished",
               "Distinct stops on announcement-affected lines: 4,446 at authoring time, 4,413 now (different set "
               "of affected lines).", "Yes"),
    "tr_042": ("Announcement list republished",
               "Ring lines affected by an announcement: 11 (hint) at authoring time, 8 now (gold returns 9 because "
               "it also matches lower-case 'ring hat'). Different set of affected lines.", "Yes"),
    "tr_045": ("Service hours republished",
               "Lines whose outbound last departure is after 23:30: 29 at authoring time, 31 now (ESHOT service-hours "
               "file updated). The gold query also counts last departures before 05:00 (88 now); it differs from "
               "the hint by design, so only the drift of the >23:30 part is observable.", "Probably (hint +2)"),
    "tr_048": ("Stop list republished",
               "Average number of stops per line: 71.922 then, 71.9375 now (stop file grew from 12,012 to 12,023 "
               "stops).", "Yes (small numeric change)"),
    "tr_054": ("Stop list republished",
               "Distinct stop names 5,351 -> 5,366; stops 12,012 -> 12,023.", "Yes"),
    "tr_055": ("Stop list republished",
               "Average stops per line by connection type: identical except METRO 59.245 -> 59.25 (and the 5th row "
               "not shown at authoring time). Caused by the updated stop file.", "Yes (small numeric change)"),
    "tr_062": ("Announcement list republished",
               "Lines ending at KONAK not affected by any announcement: 40 then, 39 now.", "Yes"),
    "tr_063": ("Stop list republished",
               "Stops served by exactly one line: 5,885 then, 5,881 now.", "Yes"),
    "tr_065": ("Announcement list republished + spelling change",
               "Still 10 announcements above the average, but the list differs (e.g. 'GÜMRÜK HATLARININ HİZMETE "
               "AÇILMASI' and 'ANADOLU AÖF ARALIK 2026 412 HAT DUYURUSU' are gone, 'KARAYA' is now 'KARYA').", "Yes"),
    "tr_066": ("Stop list republished",
               "Stops served by no line: 69 then, 77 now.", "Yes"),
    "tr_086": ("One pharmacy added to source",
               "The pharmacy list gained one pharmacy (2,066 -> 2,067) in duty region KARŞIYAKA 4: 86 -> 87. "
               "Ranking and other counts unchanged.", "Yes (one count +1)"),
    "tr_113": ("One pharmacy added to source",
               "Same added pharmacy: KARŞIYAKA 260 -> 261; ranking unchanged.", "Yes (one count +1)"),
    "tr_120": ("One pharmacy added to source",
               "Average pharmacies per duty region 26.831 -> 26.844 (2,067 / 77).", "Yes (small numeric change)"),
    "tr_124": ("One pharmacy added to source",
               "Total pharmacies 2,066 -> 2,067.", "Yes (+1)"),
}


def show(cols, rows):
    head = " | ".join(cols)
    body = "\n".join("; ".join("NULL" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v)) for v in r)
                     for r in rows[:MAX_SHOW])
    more = f"\n(+{len(rows) - MAX_SHOW} more rows)" if len(rows) > MAX_SHOW else ""
    return f"{len(rows)} rows. {head}\n{body}{more}"


def run(db, sql):
    con = sqlite3.connect(f"file:{ROOT / 'databases' / 'native' / db / (db + '.sqlite')}?mode=ro", uri=True)
    try:
        cur = con.execute(sql)
        return show([d[0] for d in cur.description], cur.fetchall())
    except sqlite3.Error as e:
        return f"ERROR: {e}"
    finally:
        con.close()


DECISIONS = ROOT / "data" / "turkish" / "native_drift_review_decisions.json"


def decision_cells(item):
    """Reviewer columns, pre-filled only from decisions the reviewer gave (PENDING stays open)."""
    if not DECISIONS.exists():
        return [None, None, None, None]
    d = json.loads(DECISIONS.read_text(encoding="utf-8"))
    x = d["decisions"].get(item)
    if not x:
        return [None, None, None, None]
    if x["decision"] == "PENDING":
        return [None, None, "PENDING final approval. Check results: reports/native_review_checks.md. " + x["comment"], None]
    return [d["reviewer"], x["decision"], x["comment"], d["date"]]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fid = {r["id"]: r for r in csv.DictReader(open(ROOT / "results" / "native_db_fidelity.csv", encoding="utf-8"))}
    drift = [i for i, r in fid.items() if not (r["rowcount_ok"] == "True" and r["shown_rows_ok"] == "True")]
    assert set(drift) == set(EXPLAIN), sorted(set(drift) ^ set(EXPLAIN))
    recs = {}
    for line in (ROOT / "data" / "processed" / "native_200.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            recs[r["id"]] = r

    wb = Workbook()
    ws = wb.active
    ws.title = "drift_review"
    cols = ["id", "db_id", "kategori", "zorluk", "soru (Turkish question)", "gold SQL",
            "authoring-time hint SQL (plan_ipucu_sql)", "original expected result (plan_veri, authoring time)",
            "current result of hint SQL", "current result of gold SQL", "difference type",
            "explanation of the difference", "gold answer changed?",
            "reviewer name", "decision", "reviewer comment", "review date (YYYY-MM-DD)"]
    ws.append(cols)
    for i in sorted(drift):
        r, am = recs[i], recs[i]["authoring_metadata"]
        kind, text, changed = EXPLAIN[i]
        ws.append([i, r["db_id"], r["source_category"], r["difficulty"], r["question_tr"], r["gold_sql"],
                   am.get("plan_ipucu_sql"), am.get("plan_veri"), run(r["db_id"], am["plan_ipucu_sql"]),
                   run(r["db_id"], r["gold_sql"]), kind, text, changed,
                   *decision_cells(i)])

    widths = [8, 13, 8, 9, 40, 50, 50, 40, 40, 40, 24, 60, 14, 20, 26, 40, 14]
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, c).column_letter].width = w
    hdr_fill, rev_fill = PatternFill("solid", fgColor="DDDDDD"), PatternFill("solid", fgColor="FFF2CC")
    for c in range(1, len(cols) + 1):
        h = ws.cell(1, c)
        h.font, h.fill = Font(bold=True), (rev_fill if c >= 14 else hdr_fill)
        h.alignment = Alignment(wrap_text=True, vertical="top")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if cell.column >= 14:
                cell.fill = rev_fill
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    dv = DataValidation(type="list", allow_blank=True, formula1='"APPROVE (keep as is),APPROVE WITH NOTE,'
                        'REVISE (versioned v1.1),EXCLUDE FROM VERIFIED SUBSET"')
    ws.add_data_validation(dv)
    dv.add(f"O2:O{ws.max_row}")

    info = wb.create_sheet("README")
    for line in [
        "TR-SQL native benchmark: review of the 19 items affected by source-data drift",
        "",
        "Why: the native databases were rebuilt on 2026-12-15 from the original İzmir BB open datasets",
        "(archive/native_snapshot_2026-12-15). For 181/200 items the authoring-time hint query reproduces",
        "the result recorded in the workbook (plan_veri). For these 19 it does not, because ESHOT",
        "announcements, stops and service hours, and the pharmacy list, were republished after authoring.",
        "",
        "Columns: 'original expected result' is the result the HINT query returned at authoring time",
        "(the workbook stores no gold-query result). 'current result' columns are computed read-only on",
        "databases/native/<db>/<db>.sqlite. Results show at most 15 rows; floats are rounded to 3 decimals.",
        "",
        "Please fill in the yellow columns for each row: reviewer name, decision (drop-down), comment, date.",
        "  APPROVE (keep as is): question + gold SQL are correct on the rebuilt database.",
        "  APPROVE WITH NOTE: correct, but the answer depends on the snapshot (note it).",
        "  REVISE (versioned v1.1): the gold query/question is wrong for the rebuilt data; describe the fix. Any fix must",
        "    keep the question's intended meaning and is applied only after review and documented.",
        "  EXCLUDE FROM VERIFIED SUBSET: the item cannot be answered faithfully (e.g. tr_029).",
        "",
        "Items needing particular attention: tr_029 (gold result now empty: 'KARAYA' renamed 'KARYA'),",
        "tr_032 (gold filters by line name, hint by line number 34; they now select different announcements).",
        "",
        "Generated by scripts/make_drift_review.py; nothing in the dataset was changed.",
    ]:
        info.append([line])
    info.column_dimensions["A"].width = 110
    OUT.parent.mkdir(exist_ok=True)
    wb.save(OUT)
    print(f"{OUT} ({len(drift)} items)")


if __name__ == "__main__":
    main()

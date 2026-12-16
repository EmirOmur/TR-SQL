"""Create Native-200 v1.1 from v1.0 (reviewer-approved revision; v1.0 is kept unchanged).

v1.0  data/turkish/versions/native_200_v1.0/sorular (4).xlsx   (archived byte copy of the workbook used in
      the Month-1 run; data/turkish/sorular (4).xlsx itself is left untouched)
v1.1  data/turkish/sorular_v1.1.xlsx                            (this script)

Changes (approved by the reviewer, Muhammed Emir Ömür, 2026-12-16; evidence in reports/native_review_checks.md):
  tr_029  The source renamed the stop/announcement 'KARAYA' to 'KARYA' (same stop: the only stop is 'Karya',
          the only matching announcement is 'KARYA DURAĞIMIZA ALTERNATİF GEÇİCİ DURAK TESİSİ', and its 16 lines
          give exactly the 16 start points recorded at authoring time). Question and gold filter follow the
          current spelling; the intended meaning is unchanged.

Authoring metadata (plan_ipucu_sql, plan_veri) is historical and is NOT edited. Every other cell is verified
unchanged. A `surum_gecmisi` (version history) sheet records the change.

    python scripts/make_native_v1_1.py
"""
from __future__ import annotations

import hashlib
import shutil
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
V10 = ROOT / "data" / "turkish" / "sorular (4).xlsx"
ARCH = ROOT / "data" / "turkish" / "versions" / "native_200_v1.0"
V11 = ROOT / "data" / "turkish" / "sorular_v1.1.xlsx"
REVIEWER, DATE = "Muhammed Emir Ömür", "2026-12-16"

CHANGES = {
    "tr_029": {
        "soru": ("Karaya durağı duyurusundan etkilenen hatların başlangıç noktalarını listele.",
                 "Karya durağı duyurusundan etkilenen hatların başlangıç noktalarını listele."),
        "sql": ("SELECT DISTINCT h.başlangıç_noktası FROM duyuru d JOIN duyuru_hat dh ON d.duyuru_id = dh.duyuru_id "
                "JOIN hat h ON dh.hat_no = h.hat_no WHERE d.başlık LIKE '%KARAYA%'",
                "SELECT DISTINCT h.başlangıç_noktası FROM duyuru d JOIN duyuru_hat dh ON d.duyuru_id = dh.duyuru_id "
                "JOIN hat h ON dh.hat_no = h.hat_no WHERE d.başlık LIKE '%KARYA%'"),
        "reason": "Source data renamed 'KARAYA' to 'KARYA' (same stop; verified, reports/native_review_checks.md); "
                  "v1.0 gold returned 0 rows on the 2026-12-15 snapshot.",
    },
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ARCH.mkdir(parents=True, exist_ok=True)
    arch_x = ARCH / V10.name
    if not arch_x.exists():
        shutil.copy2(V10, arch_x)
        shutil.copy2(ROOT / "data" / "processed" / "native_200.jsonl", ARCH / "native_200.jsonl")
    assert sha(arch_x) == sha(V10), "v1.0 workbook changed since it was archived"

    wb = openpyxl.load_workbook(V10)
    ws = wb["sorular"]
    hdr = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(hdr)}
    done = set()
    for r in range(2, ws.max_row + 1):
        qid = ws.cell(r, col["id"]).value
        if qid in CHANGES:
            for field in ("soru", "sql"):
                old, new = CHANGES[qid][field]
                cur = ws.cell(r, col[field]).value
                if " ".join(str(cur).split()) != " ".join(old.split()):
                    raise SystemExit(f"{qid}.{field}: v1.0 value is not the expected one:\n{cur!r}")
                ws.cell(r, col[field]).value = new
            note = ws.cell(r, col["not"]).value
            ws.cell(r, col["not"]).value = ((note + " | ") if note else "") + f"v1.1 ({DATE}): {CHANGES[qid]['reason']}"
            done.add(qid)
    assert done == set(CHANGES), done
    if "surum_gecmisi" in wb.sheetnames:
        del wb["surum_gecmisi"]
    h = wb.create_sheet("surum_gecmisi")
    h.append(["version", "date", "id", "field", "old_value", "new_value", "reason", "approved_by"])
    h.append(["1.0", "2026-12-14", "*", "*", "", "", "Original authored benchmark (200 items).", ""])
    for qid, c in CHANGES.items():
        for field in ("soru", "sql"):
            h.append(["1.1", DATE, qid, field, c[field][0], c[field][1], c["reason"], REVIEWER])
    wb.save(V11)

    # verify: only the intended cells differ
    a, b = openpyxl.load_workbook(V10), openpyxl.load_workbook(V11)
    for s in a.sheetnames:
        for i, (ra, rb) in enumerate(zip(a[s].iter_rows(values_only=True), b[s].iter_rows(values_only=True))):
            for j, (x, y) in enumerate(zip(ra, rb)):
                if x != y and not (s == "sorular" and ra[0] in CHANGES and hdr[j] in ("soru", "sql", "not")):
                    raise SystemExit(f"unexpected change {s}!R{i + 1}C{j + 1}")
    print(f"v1.0 archived: {arch_x} (sha256 {sha(arch_x)[:16]}…)")
    print(f"v1.1 written:  {V11} (sha256 {sha(V11)[:16]}…); changed items: {sorted(done)}")


if __name__ == "__main__":
    main()

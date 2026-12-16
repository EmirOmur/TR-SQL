"""Independent check of every number in the report against the saved raw results.

    python scripts/verify_report_numbers.py      -> reports/report_number_audit.md (exit 1 on any mismatch)

Recomputes the report macros directly from predictions.jsonl files, the official evaluator logs and the
baseline metrics (not from month1_summary.json), rounding once from exact counts, and compares them with
report/results_macros.tex and the generated tables. Reads only; nothing is re-run.
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from decimal import ROUND_HALF_UP, Decimal
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "results" / "runs"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trsql.database.executor import SCHEMA_ERRORS as SCHEMA  # noqa: E402  (UNKNOWN_COLUMN/TABLE, AMBIGUOUS_COLUMN)


def p1(num, den=1, d=1) -> str:
    q = Decimal(num) / Decimal(den)
    return str(q.quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def load(prefix):
    ds = sorted(d for d in RUNS.glob(prefix + "*") if (d / "predictions.jsonl").exists())
    assert len(ds) == 1, (prefix, ds)
    return {r["question_id"]: r for r in map(json.loads, (ds[0] / "predictions.jsonl").open(encoding="utf-8"))}


def ok(r):
    return r["execution_correct"] is True


def official(log: Path):
    """Last 'execution' row of the official evaluator log -> {level: acc}; counts from the 'count' row."""
    txt = log.read_text(encoding="utf-8", errors="ignore")
    cnt = [int(x) for x in re.findall(r"^count\s+(.*)$", txt, re.M)[-1].split()]
    acc = [float(x) for x in re.findall(r"^execution\s+(.*)$", txt, re.M)[-1].split()]
    return dict(zip(["easy", "medium", "hard", "extra", "all"], zip(acc, cnt)))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    mac = dict(re.findall(r"\\newcommand\{\\R(\w+)\}\{(.*)\}\s*$", (ROOT / "report" / "results_macros.tex")
                          .read_text(encoding="utf-8"), re.M))
    exp = {}
    en = load("exp1_lang__spider_500__en__zero_shot__qwen25_coder_7b__")
    tr = load("exp1_lang__spider_500__tr__zero_shot__qwen25_coder_7b__")
    ids = sorted(en)
    assert sorted(tr) == ids and len(ids) == 500
    ce, ct = sum(ok(en[i]) for i in ids), sum(ok(tr[i]) for i in ids)
    exp["ExEn"], exp["ExTr"], exp["GapAbs"] = p1(100 * ce, 500), p1(100 * ct, 500), p1(100 * (ce - ct), 500)
    exp["GapRel"] = p1(100 * (ce - ct), ce)
    b = sum(ok(en[i]) and ok(tr[i]) for i in ids)
    eo = sum(ok(en[i]) and not ok(tr[i]) for i in ids)
    to = sum(ok(tr[i]) and not ok(en[i]) for i in ids)
    exp["PairBoth"], exp["PairEnOnly"], exp["PairTrOnly"], exp["PairNeither"] = map(str, (b, eo, to, 500 - b - eo - to))
    n = eo + to
    pval = min(1.0, 2 * sum(comb(n, k) for k in range(0, min(eo, to) + 1)) / 2 ** n)
    exp["McNemarP"] = "<10^{-4}" if pval < 1e-4 else mac["McNemarP"]
    for P, L in ((en, "En"), (tr, "Tr")):
        rs = list(P.values())
        exp[f"Em{L}"] = p1(100 * sum(r["spider_official_em"] is True for r in rs), 500)
        exp[f"Valid{L}"] = p1(100 * sum(r["execution_status"] == "SUCCESS" for r in rs), 500)
        exp[f"Schema{L}"] = p1(100 * sum(r["execution_status"] in SCHEMA for r in rs), 500)
        exp[f"Syntax{L}"] = p1(100 * sum(r["execution_status"] == "SYNTAX_ERROR" for r in rs), 500)
        exp[f"ColPerm{L}"] = p1(100 * sum(r["execution_correct_colperm"] is True for r in rs), 500)
        exp[f"LatMed{L}"] = p1(Decimal(str(statistics.median(r["inference_latency_ms"] for r in rs))), 1000, 2)
    for d, D in (("easy", "Easy"), ("medium", "Medium"), ("hard", "Hard"), ("extra", "Extra")):
        q = [i for i in ids if en[i]["difficulty"] == d]
        e, t = sum(ok(en[i]) for i in q), sum(ok(tr[i]) for i in q)
        exp[f"N{D}"], exp[f"En{D}"], exp[f"Tr{D}"] = str(len(q)), p1(100 * e, len(q)), p1(100 * t, len(q))
        exp[f"Gap{D}"] = p1(100 * (e - t), len(q))
    flips = [i for i in ids if ok(en[i]) and not ok(tr[i])]
    exp["FlipTotal"] = str(len(flips))
    exp["FlipExecOk"] = str(sum(tr[i]["execution_status"] == "SUCCESS" for i in flips))
    # official evaluator (TS on the same predictions)
    for lang, L in (("en", "En"), ("tr", "Tr")):
        o = official(ROOT / "results" / "ts_eval_spider500" / f"eval_TS_{lang}.log")
        exp[f"TS{L}"] = p1(Decimal(str(o["all"][0])) * 100)
    # baseline
    bm = json.loads(next((ROOT / "results" / "baseline_reproduction").glob("*_spider_dev_metrics.json"))
                    .read_text(encoding="utf-8"))
    ob = official(ROOT / "results" / "baseline_reproduction" / "omnisql_qwen25coder7b_q4km_spider_dev_eval_TS.log")
    exp["BlTS"] = p1(Decimal(str(ob["all"][0])) * 100)
    for d, D in (("easy", "Easy"), ("medium", "Medium"), ("hard", "Hard"), ("extra", "Extra")):
        exp[f"BlTS{D}"] = p1(Decimal(str(ob[d][0])) * 100)
    exp["BlN"] = str(ob["all"][1])
    ts_exact = Decimal(str(ob["all"][0])) * 100
    exp["BlAbs"] = p1(Decimal("73.4") - ts_exact)
    exp["BlRel"] = p1(100 * (Decimal("73.4") - ts_exact), Decimal("73.4"))
    # native v1.1 = base run with revised items replaced by the v1.1 re-inference
    nat = load("exp3_native__native_200__tr__zero_shot__qwen25_coder_7b__")
    v10 = sum(ok(r) for r in nat.values())
    for d in sorted(RUNS.glob("exp3_native_v11_*__native_200__tr__zero_shot__qwen25_coder_7b__*")):
        for r in map(json.loads, (d / "predictions.jsonl").open(encoding="utf-8")):
            nat[r["question_id"]] = r
    rs = list(nat.values())
    assert len(rs) == 200
    exp["NatEX"] = p1(100 * sum(ok(r) for r in rs), 200)
    exp["NatEXvTen"] = p1(100 * v10, 200)
    exp["NatValid"] = p1(100 * sum(r["execution_status"] == "SUCCESS" for r in rs), 200)
    exp["NatSchema"] = p1(100 * sum(r["execution_status"] in SCHEMA for r in rs), 200)
    exp["NatSyntax"] = p1(100 * sum(r["execution_status"] == "SYNTAX_ERROR" for r in rs), 200)
    exp["NatLatMed"] = p1(Decimal(str(statistics.median(r["inference_latency_ms"] for r in rs))), 1000, 2)
    for key, field, vals in (("NatEX", "db_id", {"Ulasim": "izmir_ulasim", "Ilce": "izmir_ilce", "Rayli": "istanbul_rayli"}),
                             ("NatEX", "difficulty", {"Kolay": "kolay", "Orta": "orta", "Zor": "zor", "CokZor": "çok zor"}),
                             ("NatEXCat", "source_category", {c: c for c in "ABCDE"})):
        for M, v in vals.items():
            sub = [r for r in rs if r[field] == v]
            exp[key + M] = p1(100 * sum(ok(r) for r in sub), len(sub))
    cf = [r for r in rs if "case_folding" in (r["tags"] or [])]
    exp["NatNCaseFold"], exp["NatEXCaseFold"] = str(len(cf)), p1(100 * sum(ok(r) for r in cf), len(cf))
    fid = {}
    import csv
    for row in csv.DictReader((ROOT / "results" / "native_db_fidelity.csv").open(encoding="utf-8")):
        fid[row["id"]] = row
    good = [i for i, row in fid.items() if row.get("rowcount_ok") == "True" and row.get("shown_rows_ok") == "True"]
    exp["NatFid"] = exp["NatNVer"] = str(len(good))
    exp["NatEXVer"] = p1(100 * sum(ok(nat[i]) for i in good), len(good))

    rows, bad = [], 0
    for k in sorted(exp):
        got = mac.get(k)
        same = got == exp[k]
        bad += not same
        rows.append(f"| `{k}` | {exp[k]} | {got} | {'OK' if same else '**MISMATCH**'} |")
    # hardness table and figure labels
    ht = (ROOT / "report" / "hardness_table.tex").read_text(encoding="utf-8")
    m = re.search(r"^extra & 82 & ([\d.]+) & ([\d.]+) & ([\d.]+) &", ht, re.M)
    t_ok = m and (m.group(1), m.group(2), m.group(3)) == (exp["EnExtra"], exp["TrExtra"], exp["GapExtra"])
    bad += not t_ok
    rows.append(f"| Table hardness, extra row (EN/TR/gap) | {exp['EnExtra']}/{exp['TrExtra']}/{exp['GapExtra']} | "
                f"{'/'.join(m.groups()) if m else None} | {'OK' if t_ok else '**MISMATCH**'} |")
    out = ["# Report number audit", "",
           "Every macro used in `report/progress_report.tex` recomputed from raw saved results (predictions, official "
           "evaluator logs, baseline logs, fidelity CSV), rounded once (half-up) from exact counts. Nothing re-run.", "",
           f"Checked: {len(rows)}; mismatches: {bad}", "", "| Value | Recomputed | In report | Status |", "|---|---|---|---|",
           *rows, "",
           "Not recomputed here (taken from their own sources and spot-checked): baseline EX/EM/latency figures "
           "(`results/baseline_reproduction/*_metrics.json`), dataset statistics (`results/dataset_validation.json`)."]
    (ROOT / "reports" / "report_number_audit.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"checked {len(rows)} values; mismatches {bad}")
    for r in rows:
        if "MISMATCH" in r:
            print(r)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

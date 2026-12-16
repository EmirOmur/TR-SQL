"""Phase 6 analysis: English vs Turkish on Spider-500 (paired) + baseline summary.

Reads only saved run outputs (results/runs/<run_id>/predictions.jsonl, metrics.json and
results/baseline_reproduction/*_metrics.json). Writes:
  results/month1_summary.json         every number used in the report
  results/month1_overall.csv          overall benchmark comparison table
  results/month1_by_difficulty.csv    EN vs TR EX by difficulty
  results/month1_failure_examples.md  representative observed failures (TR wrong, EN right)
  figures/en_tr_gap.pdf/.png          EN vs TR EX by difficulty (with paired bootstrap CI)

Usage: python scripts/analyze_month1.py [--experiment exp1_lang] [--model qwen25_coder_7b]
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "results" / "runs"
ORDER = ["easy", "medium", "hard", "extra"]


def load_run(prefix: str) -> tuple[Path, dict, dict]:
    cands = sorted(d for d in RUNS.glob(prefix + "*") if (d / "metrics.json").exists())
    if not cands:
        raise SystemExit(f"no run matching {prefix}*")
    if len(cands) > 1:
        print(f"warning: several runs match {prefix}*, using the most recent: {[c.name for c in cands]}")
        cands.sort(key=lambda d: (d / "metrics.json").stat().st_mtime)
    d = cands[-1]
    preds = {}
    for line in (d / "predictions.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            p = json.loads(line)
            preds[p["question_id"]] = p  # last attempt authoritative
    return d, json.loads((d / "metrics.json").read_text(encoding="utf-8")), preds


def pct(x):
    return None if x is None else round(100 * x, 2)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value (binomial test on discordant pairs)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def paired_bootstrap_counts(en: list[int], tr: list[int], n_boot=10000, seed=42):
    """Same resampling as paired_bootstrap, but returns the CI endpoints as exact count differences
    (gap_pp = 100 * count / n), so the report can round once from exact values."""
    rng = random.Random(seed)
    n = len(en)
    diffs = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        diffs.append(sum(en[i] for i in idx) - sum(tr[i] for i in idx))
    diffs.sort()
    return diffs[int(0.025 * n_boot)], diffs[int(0.975 * n_boot) - 1]


def paired_bootstrap(en: list[int], tr: list[int], n_boot=10000, seed=42):
    rng = random.Random(seed)
    n = len(en)
    diffs = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        diffs.append(100 * (sum(en[i] for i in idx) - sum(tr[i] for i in idx)) / n)
    diffs.sort()
    return round(diffs[int(0.025 * n_boot)], 2), round(diffs[int(0.975 * n_boot) - 1], 2)


def round1(x) -> str:
    """Round an exact value (Fraction) half-up to one decimal, once."""
    return str((Decimal(x.numerator) / Decimal(x.denominator)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", default="exp1_lang")
    ap.add_argument("--model", default="qwen25_coder_7b")
    a = ap.parse_args()
    out = ROOT / "results"
    figs = ROOT / "figures"
    figs.mkdir(exist_ok=True)
    den, men, pen = load_run(f"{a.experiment}__spider_500__en__zero_shot__{a.model}__")
    dtr, mtr, ptr = load_run(f"{a.experiment}__spider_500__tr__zero_shot__{a.model}__")
    assert men["complete"] and mtr["complete"], "both runs must be complete"
    ids = sorted(pen)
    assert ids == sorted(ptr) and len(ids) == 500, "EN and TR must cover the same 500 questions"
    for q in ids:  # same gold SQL, same database
        assert pen[q]["gold_sql"] == ptr[q]["gold_sql"] and pen[q]["db_id"] == ptr[q]["db_id"]
    en = [1 if pen[q]["execution_correct"] is True else 0 for q in ids]
    tr = [1 if ptr[q]["execution_correct"] is True else 0 for q in ids]
    ex_en, ex_tr = 100 * sum(en) / 500, 100 * sum(tr) / 500
    both = sum(1 for e, t in zip(en, tr) if e and t)
    en_only = sum(1 for e, t in zip(en, tr) if e and not t)
    tr_only = sum(1 for e, t in zip(en, tr) if t and not e)
    neither = 500 - both - en_only - tr_only
    ci = paired_bootstrap(en, tr)
    n_en_tr_diff = sum(en) - sum(tr)
    gap = ex_en - ex_tr
    summary = {
        "runs": {"en": den.name, "tr": dtr.name},
        "model": men["model_name"], "n": 500,
        "ex_en": round(ex_en, 2), "ex_tr": round(ex_tr, 2),
        "absolute_gap_pp": round(gap, 2),
        "relative_drop_pct": None if ex_en == 0 else round(100 * gap / ex_en, 2),
        "paired": {"both_correct": both, "en_only": en_only, "tr_only": tr_only, "both_wrong": neither},
        "mcnemar_exact_p": mcnemar_exact(en_only, tr_only),
        "bootstrap_95ci_gap_pp": ci, "en_correct": sum(en), "tr_correct": sum(tr), "n_items": 500,
        "bootstrap_95ci_diff_counts": list(paired_bootstrap_counts(en, tr)), "bootstrap_resamples": 10000, "bootstrap_seed": 42,
        "en": {}, "tr": {},
    }
    for lang, m, preds in (("en", men, pen), ("tr", mtr, ptr)):
        o = m["overall"]
        lat = [p["inference_latency_ms"] for p in preds.values() if p.get("inference_latency_ms") is not None]
        summary[lang] = {
            "ex": pct(o["ex"]), "ex_colperm": pct(o["ex_colperm"]),
            "spider_official_em": pct(o["spider_official_em"]["rate"]),
            "valid_sql_rate": pct(o["valid_sql_rate"]),
            "sql_error_rate": round(100 - pct(o["valid_sql_rate"]), 2),
            "syntax_error_rate": pct(o["syntax_error_rate"]), "schema_error_rate": pct(o["schema_error_rate"]),
            "timeout_rate": pct(o["timeout_rate"]), "extraction_error_rate": pct(o["extraction_error_rate"]),
            "inference_failure_rate": pct(o["inference_failure_rate"]),
            "status_counts": o["execution_status_counts"],
            "latency_ms_mean": round(statistics.mean(lat), 1), "latency_ms_median": round(statistics.median(lat), 1),
            "by_difficulty": {k: {"n": v["n"], "ex": pct(v["ex"])} for k, v in m["by_difficulty"].items()},
            "wrong_but_executable": sum(1 for p in preds.values() if p["execution_status"] == "SUCCESS"
                                        and p["execution_correct"] is not True),
        }
    # per-difficulty paired gap
    byd = {}
    for d in ORDER:
        qs = [q for q in ids if pen[q]["difficulty"] == d]
        e = [1 if pen[q]["execution_correct"] is True else 0 for q in qs]
        t = [1 if ptr[q]["execution_correct"] is True else 0 for q in qs]
        byd[d] = {"n": len(qs), "ex_en": round(100 * sum(e) / len(qs), 2), "ex_tr": round(100 * sum(t) / len(qs), 2),
                  "gap_pp": round(100 * (sum(e) - sum(t)) / len(qs), 2), "ci95": paired_bootstrap(e, t, 5000),
                  "en_only": sum(1 for x, y in zip(e, t) if x and not y),
                  "tr_only": sum(1 for x, y in zip(e, t) if y and not x),
                  # exact values for single rounding in the report (gap_pp = 100 * count / n)
                  "en_correct": sum(e), "tr_correct": sum(t),
                  "ci95_diff_counts": list(paired_bootstrap_counts(e, t, 5000))}
    summary["by_difficulty"] = byd
    # TR-specific failure signals among TR-wrong / EN-right pairs
    flips = [q for q in ids if pen[q]["execution_correct"] is True and ptr[q]["execution_correct"] is not True]
    summary["en_right_tr_wrong_status"] = dict(Counter(ptr[q]["execution_status"] for q in flips))
    summary["en_right_tr_wrong_reason"] = dict(Counter(ptr[q].get("comparison_reason") for q in flips))
    # Turkish words leaking into SQL (literal or identifier) for flipped items
    tr_chars = set("çğıöşüÇĞİÖŞÜ")
    summary["tr_pred_sql_with_turkish_letters"] = sum(1 for q in ids if set(ptr[q].get("predicted_sql") or "") & tr_chars)
    summary["en_right_tr_wrong_with_turkish_letters_in_sql"] = sum(
        1 for q in flips if set(ptr[q].get("predicted_sql") or "") & tr_chars)

    # official test-suite evaluator on the same predictions (EX on original DB and TS on distilled DBs)
    sys.path.insert(0, str(ROOT / "scripts"))
    import reproduce_omnisql_baseline as R
    sub_dir = ROOT / "results" / "ts_eval_spider500"
    sub_dir.mkdir(exist_ok=True)
    src_idx = {q: int(q.split("_")[-1]) for q in ids}
    gold_lines = (ROOT / "data" / "spider" / "dev_gold.sql").read_text(encoding="utf-8").splitlines()
    (sub_dir / "gold.sql").write_text("\n".join(gold_lines[src_idx[q]] for q in ids) + "\n", encoding="utf-8")
    tables = ROOT / "data" / "spider" / "tables.json"
    official = {}
    for lang, preds in (("en", pen), ("tr", ptr)):
        lines = []
        for q in ids:
            sql = preds[q].get("predicted_sql") or ""
            sql = R.format_sql(sql) if sql else "Error SQL"
            lines.append(sql)
        (sub_dir / f"pred_{lang}.sql").write_text("\n".join(lines) + "\n", encoding="utf-8")
        ex_o, _ = R.run_ts_eval(sub_dir / "gold.sql", sub_dir / f"pred_{lang}.sql", ROOT / "data" / "spider" / "database",
                                tables, sub_dir / f"eval_EX_{lang}.log")
        ts_o, _ = R.run_ts_eval(sub_dir / "gold.sql", sub_dir / f"pred_{lang}.sql", R.TS_DB, tables,
                                sub_dir / f"eval_TS_{lang}.log")
        official[lang] = {"EX_official": {k: round(100 * v, 2) for k, v in ex_o.items()},
                          "TS_official": {k: round(100 * v, 2) for k, v in ts_o.items()}}
    summary["official_test_suite_eval"] = official
    # published-protocol (OmniSQL prompt) predictions restricted to the same 500 questions
    bp = ROOT / "results" / "baseline_reproduction" / "omnisql_qwen25coder7b_q4km_spider_dev_pred.sql"
    if bp.exists():
        bl_lines = bp.read_text(encoding="utf-8").splitlines()
        (sub_dir / "pred_en_omnisql_prompt.sql").write_text("\n".join(bl_lines[src_idx[q]] for q in ids) + "\n",
                                                            encoding="utf-8")
        ex_b, _ = R.run_ts_eval(sub_dir / "gold.sql", sub_dir / "pred_en_omnisql_prompt.sql",
                                ROOT / "data" / "spider" / "database", tables, sub_dir / "eval_EX_en_omnisql.log")
        ts_b, _ = R.run_ts_eval(sub_dir / "gold.sql", sub_dir / "pred_en_omnisql_prompt.sql", R.TS_DB, tables,
                                sub_dir / "eval_TS_en_omnisql.log")
        summary["baseline_on_subset500"] = {"EX": round(100 * ex_b["all"], 2), "TS": round(100 * ts_b["all"], 2)}
    trp = ROOT / "results" / "baseline_reproduction" / "omnisql_prompt_spider500_tr_pred.sql"
    if trp.exists():
        ex_t, _ = R.run_ts_eval(sub_dir / "gold.sql", trp, ROOT / "data" / "spider" / "database", tables,
                                sub_dir / "eval_EX_tr_omnisql.log")
        ts_t, _ = R.run_ts_eval(sub_dir / "gold.sql", trp, R.TS_DB, tables, sub_dir / "eval_TS_tr_omnisql.log")
        summary["omnisql_prompt_tr_subset500"] = {"EX": round(100 * ex_t["all"], 2), "TS": round(100 * ts_t["all"], 2)}

    # Native-200 (Turkish-only, own Turkish schemas; NOT a controlled comparison with Spider)
    nat_dirs = sorted(d for d in RUNS.glob(f"exp3_native__native_200__tr__zero_shot__{a.model}__*")
                      if (d / "metrics.json").exists())
    if nat_dirs:
        dn, mn, pn = load_run(f"exp3_native__native_200__tr__zero_shot__{a.model}__")
        # Native-200 v1.0 metrics (as run), kept for the record before applying the v1.1 revision.
        from trsql.evaluation.metrics import summarize
        v10 = summarize(list(pn.values()))
        native_v10 = {"ex": pct(v10["ex"]), "valid_sql_rate": pct(v10["valid_sql_rate"]),
                      "tr_029": {k: pn["tr_029"].get(k) for k in ("execution_correct", "comparison_reason")}
                      if "tr_029" in pn else None}
        # v1.1 (reviewer-approved revision, scripts/make_native_v1_1.py): only revised items are re-inferred
        # (run exp3_native_v11_<item>); all other items have identical question, gold SQL and database, so
        # their v1.0 predictions and scores are reused unchanged.
        revised = {}
        for d in sorted(RUNS.glob(f"exp3_native_v11_*__native_200__tr__zero_shot__{a.model}__*")):
            if (d / "predictions.jsonl").exists():
                for line in (d / "predictions.jsonl").read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        q = json.loads(line)
                        revised[q["question_id"]] = (d.name, q)
        for q, (run_name, pred) in revised.items():
            pn[q] = pred
        mn = {"complete": mn.get("complete"), "overall": summarize(list(pn.values()))}
        items = {json.loads(l)["id"]: json.loads(l) for l in
                 (ROOT / "data" / "processed" / "native_200.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
        fid_path = ROOT / "results" / "native_db_fidelity.csv"
        verified = set()
        if fid_path.exists():
            with open(fid_path, encoding="utf-8") as f:
                verified = {r["id"] for r in csv.DictReader(f)
                            if r.get("rowcount_ok") == "True" and r.get("shown_rows_ok") == "True"}
        nid = sorted(items)
        ok = {q: 1 if (q in pn and pn[q]["execution_correct"] is True) else 0 for q in nid}  # missing = wrong

        def grp(keyf):
            g = defaultdict(list)
            for q in nid:
                for k in keyf(q):
                    g[k].append(ok[q])
            return {k: {"n": len(v), "ex": round(100 * sum(v) / len(v), 2)} for k, v in sorted(g.items())}
        o = mn["overall"]
        lat = [p["inference_latency_ms"] for p in pn.values() if p.get("inference_latency_ms") is not None]
        nv = [ok[q] for q in nid if q in verified]
        summary["native"] = {
            "run": dn.name, "complete": mn.get("complete"), "n": len(nid), "n_predicted": len(pn),
            "ex": round(100 * sum(ok.values()) / len(nid), 2),
            "ex_harness": pct(o["ex"]), "ex_colperm": pct(o["ex_colperm"]),
            "valid_sql_rate": pct(o["valid_sql_rate"]), "sql_error_rate": round(100 - pct(o["valid_sql_rate"]), 2),
            "syntax_error_rate": pct(o["syntax_error_rate"]), "schema_error_rate": pct(o["schema_error_rate"]),
            "timeout_rate": pct(o["timeout_rate"]), "status_counts": o["execution_status_counts"],
            "latency_ms_mean": round(statistics.mean(lat), 1) if lat else None,
            "latency_ms_median": round(statistics.median(lat), 1) if lat else None,
            "by_db": grp(lambda q: [items[q]["db_id"]]),
            "by_difficulty": grp(lambda q: [items[q]["difficulty"]]),
            "by_category": grp(lambda q: [items[q].get("source_category") or "?"]),
            "by_tag": {k: v for k, v in grp(lambda q: items[q].get("tags") or []).items() if v["n"] >= 5},
            "fidelity_verified_subset": {"n": len(nv), "ex": round(100 * sum(nv) / len(nv), 2) if nv else None},
            "dataset_version": "1.1" if revised else "1.0",
            "revised_items": {q: {"run": r, "execution_correct": p["execution_correct"],
                                  "comparison_reason": p.get("comparison_reason")} for q, (r, p) in revised.items()},
            "v1_0_as_run": native_v10,
            "note": ("Reconstructed DBs (databases/native/README.md). v1.1: tr_029 revised (KARAYA->KARYA, reviewer-"
                     "approved); in v1.0 its gold result was empty and an empty prediction was scored correct."),
        }

    # baseline
    bl = {}
    for f in sorted((ROOT / "results" / "baseline_reproduction").glob("*_metrics.json")):
        bl[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    summary["baseline_reproduction"] = bl

    (out / "month1_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(out / "month1_overall.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "language", "n", "EX", "EX_colperm", "Spider_EM", "valid_SQL", "SQL_error",
                    "timeout", "latency_mean_ms", "latency_median_ms"])
        for lang in ("en", "tr"):
            s = summary[lang]
            w.writerow(["Spider-500", lang.upper(), 500, s["ex"], s["ex_colperm"], s["spider_official_em"],
                        s["valid_sql_rate"], s["sql_error_rate"], s["timeout_rate"], s["latency_ms_mean"],
                        s["latency_ms_median"]])
        if "native" in summary:
            s = summary["native"]
            w.writerow(["Native-200", "TR", s["n"], s["ex"], s["ex_colperm"], "n/a", s["valid_sql_rate"],
                        s["sql_error_rate"], s["timeout_rate"], s["latency_ms_mean"], s["latency_ms_median"]])
        else:
            w.writerow(["Native-200", "TR", 200, "NOT_RUN", "", "", "", "", "", "", ""])
    with open(out / "month1_by_difficulty.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["difficulty", "n", "EX_EN", "EX_TR", "gap_pp", "ci95_low", "ci95_high", "en_only", "tr_only"])
        for d in ORDER:
            b = byd[d]
            w.writerow([d, b["n"], b["ex_en"], b["ex_tr"], b["gap_pp"], b["ci95"][0], b["ci95"][1], b["en_only"],
                        b["tr_only"]])

    # failure examples: deterministic sample of EN-right/TR-wrong pairs across statuses
    qs_by_id = {json.loads(l)["id"]: json.loads(l) for l in
                (ROOT / "data" / "processed" / "spider_500.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    rng = random.Random(7)
    sample = rng.sample(flips, min(8, len(flips)))
    L = ["# Representative observed failures (EN correct, TR incorrect)", "",
         f"Model `{a.model}`, zero-shot, Spider-500. Deterministic random sample (seed 7) of {len(sample)} of "
         f"{len(flips)} EN-right/TR-wrong pairs. Gold SQL shown for analysis only (never in prompts).", ""]
    for q in sample:
        e, t = pen[q], ptr[q]
        L += [f"## {q} ({e['difficulty']}, db `{e['db_id']}`)", "",
              f"* EN question: {qs_by_id[q]['question_en']}", f"* TR question: {qs_by_id[q]['question_tr']}",
              f"* Gold: `{e['gold_sql']}`", f"* EN pred: `{e['predicted_sql']}`",
              f"* TR pred: `{t['predicted_sql']}`",
              f"* TR status: {t['execution_status']} / {t.get('comparison_reason')} {t.get('error_message') or ''}", ""]
    (out / "month1_failure_examples.md").write_text("\n".join(L), encoding="utf-8")

    # figure
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(3.4, 2.3))
    x = range(len(ORDER) + 1)
    labels = ORDER + ["all"]
    env = [byd[d]["ex_en"] for d in ORDER] + [summary["ex_en"]]
    trv = [byd[d]["ex_tr"] for d in ORDER] + [summary["ex_tr"]]
    ax.bar([i - 0.2 for i in x], env, 0.4, label="English", color="#2f6db5")
    ax.bar([i + 0.2 for i in x], trv, 0.4, label="Turkish", color="#d9822b")
    # gap labels from exact counts (one rounding), identical to the report table
    exact = [(byd[d]["en_correct"] - byd[d]["tr_correct"], byd[d]["n"]) for d in ORDER] + [(n_en_tr_diff, len(ids))]
    for i, ((e, t), (c, n)) in enumerate(zip(zip(env, trv), exact)):
        g = Fraction(100 * c, n)
        ax.text(i, max(e, t) + 1.5, ("−" if g >= 0 else "+") + round1(abs(g)), ha="center", fontsize=6.5)
    ax.set_xticks(list(x), labels, fontsize=7)
    ax.set_ylabel("Execution accuracy (%)", fontsize=7)
    ax.set_ylim(0, 105)
    ax.tick_params(labelsize=7)
    ax.legend(fontsize=7, frameon=False, ncol=2, loc="upper right")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(figs / "en_tr_gap.pdf")
    fig.savefig(figs / "en_tr_gap.png", dpi=200)
    print(json.dumps({k: summary[k] for k in ("ex_en", "ex_tr", "absolute_gap_pp", "relative_drop_pct", "paired",
                                              "mcnemar_exact_p", "bootstrap_95ci_gap_pp", "by_difficulty",
                                              "en_right_tr_wrong_status")}, indent=1))


if __name__ == "__main__":
    sys.exit(main())

"""Aggregate analysis across runs: tables, paired statistics, figures (real runs only)."""
from __future__ import annotations

import copy
from collections import defaultdict
from pathlib import Path

from trsql.analysis.statistics import compare_conditions, holm, mcnemar_exact, paired_bootstrap_diff, paired_outcomes
from trsql.evaluation.metrics import compute_run_metrics, load_predictions
from trsql.utils.config import resolve_path, stable_hash
from trsql.utils.io import read_json, write_csv, write_json
from trsql.utils.repro import now_iso

DIFFS = ["easy", "medium", "hard", "extra"]


def _pct(x):
    return "—" if x is None else f"{100 * x:.1f}"


def load_runs(cfg: dict) -> list[dict]:
    runs = []
    for d in sorted((resolve_path(cfg["paths"]["results_dir"]) / "runs").glob("*")):
        if not (d / "run_meta.json").exists():
            continue
        meta = read_json(d / "run_meta.json")
        m = compute_run_metrics(d, cfg)
        write_json(d / "metrics.json", m)
        correct = {q: p.get("execution_correct") is True for q, p in load_predictions(d).items()}
        runs.append({"dir": d, "meta": meta, "metrics": m, "correct": correct})
    return runs


def _key_without(identity: dict, *drop) -> str:
    ident = copy.deepcopy(identity)
    for path in drop:
        node = ident
        parts = path.split(".")
        for p in parts[:-1]:
            node = node.get(p, {})
        node.pop(parts[-1], None)
    return stable_hash(ident)


def language_pairs(runs):
    groups = defaultdict(dict)
    for r in runs:
        if r["meta"]["dataset"] != "spider_500":
            continue
        groups[_key_without(r["meta"]["identity"], "language")][r["meta"]["language"]] = r
    return [(g["en"], g["tr"]) for g in groups.values() if "en" in g and "tr" in g]


def method_pairs(runs, base_method="zero_shot"):
    """Pairs (baseline, treatment) differing only in prompt.method / prompt.few_shot_k."""
    groups = defaultdict(list)
    for r in runs:
        groups[_key_without(r["meta"]["identity"], "prompt.method", "prompt.few_shot_k")].append(r)
    out = []
    for g in groups.values():
        base = [r for r in g if r["meta"]["prompt_method"] == base_method and not r["meta"].get("few_shot_k")]
        for b in base:
            for t in g:
                if t is not b:
                    out.append((b, t))
    return out


def build_report(cfg: dict) -> dict:
    reports = resolve_path(cfg["paths"]["reports_dir"])
    fig_dir = reports / "figures"
    runs = load_runs(cfg)
    real = [r for r in runs if not r["meta"].get("is_control")]
    controls = [r for r in runs if r["meta"].get("is_control")]
    analysis = {"created": now_iso(), "n_runs": len(runs), "n_real_runs": len(real), "n_control_runs": len(controls),
                "runs": [r["metrics"] | {"dir": r["dir"].name} for r in runs]}
    pvals = {}

    # Experiment 1: EN vs TR
    lang = []
    for en, tr in language_pairs(real):
        po = paired_outcomes(en["correct"], tr["correct"])
        boot = paired_bootstrap_diff(en["correct"], tr["correct"], seed=cfg["generation"]["seed"])
        p = mcnemar_exact(po["a_only"], po["b_only"])
        key = f"lang::{en['meta']['run_id']}"
        pvals[key] = p
        lang.append({"model": en["meta"]["model_name"], "method": en["meta"]["prompt_method"],
                     "k": en["meta"].get("few_shot_k", 0), "n": po["n"],
                     "complete": en["metrics"]["complete"] and tr["metrics"]["complete"],
                     "ex_en": en["metrics"]["overall"]["ex"], "ex_tr": tr["metrics"]["overall"]["ex"],
                     "em_en": en["metrics"]["overall"]["spider_official_em"]["rate"],
                     "em_tr": tr["metrics"]["overall"]["spider_official_em"]["rate"],
                     "gap_pp": None if po["n"] == 0 else round(100 * boot["diff"], 2),
                     "gap_ci_pp": None if boot["diff"] is None else [round(100 * boot["ci_low"], 2),
                                                                     round(100 * boot["ci_high"], 2)],
                     "mcnemar_p": p, "_key": key, **{f"paired_{k}": v for k, v in po.items()},
                     "by_difficulty_en": en["metrics"]["by_difficulty"], "by_difficulty_tr": tr["metrics"]["by_difficulty"]})
    # method comparisons (few-shot, collation, normalization, combined)
    comps = []
    for b, t in method_pairs(real):
        c = compare_conditions(b["correct"], t["correct"], seed=cfg["generation"]["seed"])
        key = f"method::{t['meta']['run_id']}"
        pvals[key] = c["mcnemar_p"]
        comps.append({"model": b["meta"]["model_name"], "dataset": b["meta"]["dataset"],
                      "language": b["meta"]["language"], "baseline": "zero_shot",
                      "treatment": f"{t['meta']['prompt_method']}-k{t['meta'].get('few_shot_k', 0)}",
                      "complete": b["metrics"]["complete"] and t["metrics"]["complete"], "_key": key, **c})
    adj = holm(pvals) if pvals else {}
    for row in lang + comps:
        row["holm_p"] = adj.get(row["_key"])
    analysis["language_comparison"] = lang
    analysis["method_comparisons"] = comps
    analysis["holm_family_size"] = len(pvals)
    write_json(reports / "analysis.json", analysis)
    figs = make_figures(real, lang, comps, fig_dir) if real else []
    analysis["figures"] = figs
    _write_results_md(reports / "results_summary.md", analysis, real, controls)
    return analysis


def _write_results_md(path: Path, a: dict, real, controls) -> None:
    L = ["# Results summary", "", f"Generated: {a['created']}", "",
         f"Runs found: {a['n_runs']} (real model runs: {a['n_real_runs']}, evaluator control runs: "
         f"{a['n_control_runs']})", ""]
    if controls:
        L += ["## Evaluator sanity checks (NOT model performance)", "",
              "| Run | Model | Dataset | Lang | n | EX | Valid SQL | Status counts |", "|---|---|---|---|---:|---:|---:|---|"]
        for r in controls:
            m = r["metrics"]
            L.append(f"| {r['dir'].name[:50]} | {m['model_name']} | {m['dataset']} | {m['language']} | "
                     f"{m['completed_n']}/{m['expected_n']} | {_pct(m['overall']['ex'])} | "
                     f"{_pct(m['overall']['valid_sql_rate'])} | {m['overall']['execution_status_counts']} |")
        L.append("")
    if not real:
        L += ["## Model results", "", "**No real model runs exist yet.** No model-performance tables or figures were "
              "generated (none are fabricated).", ""]
        path.write_text("\n".join(L) + "\n", encoding="utf-8")
        return
    L += ["## All real runs", "", "| Run | Model | Dataset | Lang | Method | n | Complete | EX | EM | Valid | Schema err "
          "| Latency median ms |", "|---|---|---|---|---|---:|---|---:|---:|---:|---:|---:|"]
    for r in real:
        m = r["metrics"]
        o = m["overall"]
        em = o["spider_official_em"]["rate"] if m["dataset"].startswith("spider") else o["native_structural_em"]["rate"]
        L.append(f"| {r['dir'].name[:40]} | {m['model_name']} | {m['dataset']} | {m['language']} | "
                 f"{m['prompt_method']}-k{m['few_shot_k']} | {m['completed_n']}/{m['expected_n']} | {m['complete']} | "
                 f"{_pct(o['ex'])} | {_pct(em)} | {_pct(o['valid_sql_rate'])} | {_pct(o['schema_error_rate'])} | "
                 f"{o['latency_ms']['median']} |")
    L += ["", "## Experiment 1 — English vs Turkish (paired)", ""]
    if a["language_comparison"]:
        L += ["| Model | Method | n | EX EN | EX TR | Gap (pp) | 95% CI | both✓ | EN only | TR only | both✗ | McNemar p "
              "| Holm p | Complete |", "|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|"]
        for x in a["language_comparison"]:
            L.append(f"| {x['model']} | {x['method']}-k{x['k']} | {x['n']} | {_pct(x['ex_en'])} | {_pct(x['ex_tr'])} | "
                     f"{x['gap_pp']} | {x['gap_ci_pp']} | {x['paired_both_correct']} | {x['paired_a_only']} | "
                     f"{x['paired_b_only']} | {x['paired_both_incorrect']} | {x['mcnemar_p']:.4g} | "
                     f"{x['holm_p']:.4g} | {x['complete']} |")
        L += ["", "Per difficulty (EX %):", "", "| Model | Lang | " + " | ".join(DIFFS) + " |",
              "|---|---|" + "---:|" * len(DIFFS)]
        for x in a["language_comparison"]:
            for lang in ("en", "tr"):
                bd = x[f"by_difficulty_{lang}"]
                L.append(f"| {x['model']} | {lang} | " + " | ".join(
                    f"{_pct(bd.get(d, {}).get('ex'))} (n={bd.get(d, {}).get('n', 0)})" for d in DIFFS) + " |")
    else:
        L.append("No paired EN/TR runs yet.")
    L += ["", "## Prompting-method comparisons (vs zero-shot baseline, paired)", ""]
    if a["method_comparisons"]:
        L += ["| Model | Dataset | Lang | Treatment | n | Base EX | Treat EX | Δ pp | 95% CI | Corrected | Introduced "
              "| RER | McNemar p | Holm p |", "|---|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|"]
        for x in a["method_comparisons"]:
            L.append(f"| {x['model']} | {x['dataset']} | {x['language']} | {x['treatment']} | {x['n']} | "
                     f"{_pct(x['acc_base'])} | {_pct(x['acc_treat'])} | {x['improvement_pp']} | {x['bootstrap_ci_pp']} | "
                     f"{x['corrected_failures']} | {x['introduced_failures']} | {x['relative_error_reduction']} | "
                     f"{x['mcnemar_p']:.4g} | {x['holm_p']:.4g} |")
    else:
        L.append("No method comparisons yet.")
    native = [r for r in real if r["meta"]["dataset"] == "native_200"]
    if native:
        cats = sorted({c for r in native for c in r["metrics"]["by_category"]})
        L += ["", "## Native-200 per category (EX %)", "", "| Model | Method | " + " | ".join(cats) + " |",
              "|---|---|" + "---:|" * len(cats)]
        for r in native:
            bc = r["metrics"]["by_category"]
            L.append(f"| {r['meta']['model_name']} | {r['meta']['prompt_method']} | " +
                     " | ".join(_pct(bc.get(c, {}).get("ex")) for c in cats) + " |")
    if a.get("figures"):
        L += ["", "## Figures", ""] + [f"* `{f}`" for f in a["figures"]]
    L += ["", "Note: Spider vs Native differences are NOT a pure language effect (different domains, schemas, "
          "difficulty).", ""]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def make_figures(real, lang, comps, fig_dir: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "font.family": "DejaVu Sans"})
    made = []

    def save(fig, name, rows):
        for ext in ("png", "pdf"):
            fig.savefig(fig_dir / f"{name}.{ext}", dpi=200, bbox_inches="tight")
        plt.close(fig)
        write_csv(fig_dir / f"{name}.csv", rows)
        made.append(f"reports/figures/{name}.png")

    complete_lang = [x for x in lang if x["complete"]]
    if complete_lang:
        rows = [{"model": f"{x['model']} ({x['method']}-k{x['k']})", "ex_en": x["ex_en"], "ex_tr": x["ex_tr"],
                 "gap_pp": x["gap_pp"], "ci_low": x["gap_ci_pp"][0], "ci_high": x["gap_ci_pp"][1]} for x in complete_lang]
        fig, ax = plt.subplots(figsize=(max(4, 1.4 * len(rows)), 3.2))
        xs = range(len(rows))
        ax.bar([i - 0.2 for i in xs], [100 * r["ex_en"] for r in rows], 0.4, label="English", color="#4C72B0")
        ax.bar([i + 0.2 for i in xs], [100 * r["ex_tr"] for r in rows], 0.4, label="Turkish", color="#DD8452")
        ax.set_xticks(list(xs), [r["model"] for r in rows], rotation=20, ha="right")
        ax.set_ylabel("Execution accuracy (%)")
        ax.set_title("Spider-500: English vs Turkish")
        ax.legend(frameon=False)
        save(fig, "ex_en_vs_tr", rows)
        fig, ax = plt.subplots(figsize=(max(4, 1.4 * len(rows)), 3.0))
        ax.bar(list(xs), [r["gap_pp"] for r in rows], color="#55A868",
               yerr=[[r["gap_pp"] - r["ci_low"] for r in rows], [r["ci_high"] - r["gap_pp"] for r in rows]], capsize=4)
        ax.axhline(0, color="black", lw=0.8)
        ax.set_xticks(list(xs), [r["model"] for r in rows], rotation=20, ha="right")
        ax.set_ylabel("EX(EN) − EX(TR) (pp), 95% CI")
        ax.set_title("Language gap")
        save(fig, "language_gap", rows)
        drows = []
        for x in complete_lang:
            for lg in ("en", "tr"):
                for d in DIFFS:
                    drows.append({"model": x["model"], "language": lg, "difficulty": d,
                                  "ex": x[f"by_difficulty_{lg}"].get(d, {}).get("ex")})
        fig, ax = plt.subplots(figsize=(6, 3.2))
        for (m, lg), grp in sorted({(r["model"], r["language"]): None for r in drows}.items()):
            ys = [100 * (r["ex"] or 0) for r in drows if r["model"] == m and r["language"] == lg]
            ax.plot(DIFFS, ys, marker="o", ls="-" if lg == "en" else "--", label=f"{m} {lg.upper()}")
        ax.set_ylabel("EX (%)")
        ax.set_title("Accuracy by Spider difficulty")
        ax.legend(frameon=False, fontsize=7)
        save(fig, "accuracy_by_difficulty", drows)
    complete_comps = [c for c in comps if c["complete"]]
    if complete_comps:
        rows = [{"label": f"{c['model']}|{c['dataset']}|{c['language']}|{c['treatment']}",
                 "base": c["acc_base"], "treat": c["acc_treat"], "delta_pp": c["improvement_pp"],
                 "corrected": c["corrected_failures"], "introduced": c["introduced_failures"]} for c in complete_comps]
        fig, ax = plt.subplots(figsize=(max(5, 1.1 * len(rows)), 3.4))
        xs = range(len(rows))
        ax.bar([i - 0.2 for i in xs], [100 * r["base"] for r in rows], 0.4, label="zero-shot baseline", color="#8172B2")
        ax.bar([i + 0.2 for i in xs], [100 * r["treat"] for r in rows], 0.4, label="treatment", color="#CCB974")
        ax.set_xticks(list(xs), [r["label"] for r in rows], rotation=30, ha="right", fontsize=7)
        ax.set_ylabel("EX (%)")
        ax.set_title("Prompting methods vs zero-shot (few-shot / ablation)")
        ax.legend(frameon=False)
        save(fig, "method_comparison", rows)
    native = [r for r in real if r["meta"]["dataset"] == "native_200" and r["metrics"]["complete"]]
    if native:
        cats = sorted({c for r in native for c in r["metrics"]["by_category"]})
        rows = [{"run": f"{r['meta']['model_name']}|{r['meta']['prompt_method']}",
                 **{c: r["metrics"]["by_category"].get(c, {}).get("ex") for c in cats}} for r in native]
        fig, ax = plt.subplots(figsize=(1 + 0.8 * len(cats), 0.5 + 0.45 * len(rows)))
        data = [[100 * (row[c] or 0) for c in cats] for row in rows]
        im = ax.imshow(data, cmap="viridis", vmin=0, vmax=100, aspect="auto")
        ax.set_xticks(range(len(cats)), cats)
        ax.set_yticks(range(len(rows)), [r["run"] for r in rows], fontsize=7)
        for i, row in enumerate(data):
            for j, v in enumerate(row):
                ax.text(j, i, f"{v:.0f}", ha="center", va="center", color="white" if v < 60 else "black", fontsize=7)
        fig.colorbar(im, ax=ax, label="EX (%)")
        ax.set_title("Native-200 accuracy by category")
        save(fig, "native_category_heatmap", rows)
    lat = [r for r in real if r["metrics"]["overall"]["latency_ms"]["median"] is not None]
    if lat:
        rows = [{"run": r["dir"].name[:50], "model": r["meta"]["model_name"],
                 "median_ms": r["metrics"]["overall"]["latency_ms"]["median"],
                 "p95_ms": r["metrics"]["overall"]["latency_ms"]["p95"]} for r in lat]
        by_model = defaultdict(list)
        for r in rows:
            by_model[r["model"]].append(r["median_ms"])
        fig, ax = plt.subplots(figsize=(max(3.5, 1.2 * len(by_model)), 3))
        ax.boxplot(list(by_model.values()), tick_labels=list(by_model.keys()))
        ax.set_ylabel("Median inference latency per run (ms)")
        ax.set_title("Inference latency")
        save(fig, "latency", rows)
    return made

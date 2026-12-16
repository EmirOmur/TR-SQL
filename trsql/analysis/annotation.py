"""Annotation sampling (deterministic, stratified, blinded) and inter-annotator agreement."""
from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict
from pathlib import Path

from trsql.analysis.statistics import cohens_kappa
from trsql.analysis.taxonomy import CONFIDENCE, LABELS, auto_suggest, guidelines_markdown
from trsql.evaluation.metrics import load_predictions
from trsql.utils.io import read_json, write_csv, write_json
from trsql.utils.repro import now_iso

ANNOTATION_COLUMNS = ["annotation_id", "dataset", "db_id", "question_language", "question", "gold_sql",
                      "predicted_sql", "gold_result_preview", "predicted_result_preview", "execution_error",
                      "auto_suggestion", "primary_error", "secondary_errors", "root_cause_confidence",
                      "annotator_id", "annotation_notes"]


def collect_failures(results_dir: Path, include_controls: bool = False) -> tuple[list[dict], list[str]]:
    failures, runs = [], []
    for run_dir in sorted((results_dir / "runs").glob("*")):
        meta_p = run_dir / "run_meta.json"
        if not meta_p.exists():
            continue
        meta = read_json(meta_p)
        if meta.get("is_control") and not include_controls:
            continue
        runs.append(meta["run_id"])
        for p in load_predictions(run_dir).values():
            if p.get("execution_correct") is False:
                p = dict(p)
                p["_condition"] = f"{meta['prompt_method']}-k{meta.get('few_shot_k', 0)}"
                failures.append(p)
    return failures, runs


def _h(seed: int, s: str) -> str:
    return hashlib.sha256(f"{seed}:{s}".encode()).hexdigest()


def stratified_sample(failures: list[dict], size: int, seed: int) -> list[dict]:
    """Proportional allocation (largest remainder) over strata
    (dataset, language, model, difficulty, condition, category); seeded hash order within strata."""
    if len(failures) <= size:
        return sorted(failures, key=lambda p: _h(seed, p["prediction_id"]))
    strata = defaultdict(list)
    for p in failures:
        strata[(p["dataset"], p["language"], p["model_name"], str(p["difficulty"]), p["_condition"],
                str(p.get("source_category")))].append(p)
    total = len(failures)
    quotas = {k: size * len(v) / total for k, v in strata.items()}
    alloc = {k: math.floor(q) for k, q in quotas.items()}
    rest = size - sum(alloc.values())
    for k in sorted(quotas, key=lambda k: (-(quotas[k] - alloc[k]), _h(seed, str(k))))[:rest]:
        alloc[k] += 1
    out = []
    for k, v in strata.items():
        out += sorted(v, key=lambda p: _h(seed, p["prediction_id"]))[: alloc[k]]
    return sorted(out, key=lambda p: _h(seed, p["prediction_id"]))


def question_text(cfg: dict, p: dict) -> str:
    from trsql.datasets.registry import load_dataset
    recs = {r["id"]: r for r in load_dataset(cfg, p["dataset"])}
    return recs[p["question_id"]].get(f"question_{p['language']}")


def write_annotation_files(cfg: dict, size: int = 250, seed: int = 42, include_controls: bool = False) -> dict:
    from trsql.utils.config import resolve_path
    results_dir = resolve_path(cfg["paths"]["results_dir"])
    ann_dir = resolve_path(cfg["paths"]["annotations_dir"])
    ann_dir.mkdir(parents=True, exist_ok=True)
    (ann_dir / "annotation_guidelines.md").write_text(guidelines_markdown(), encoding="utf-8")
    failures, runs = collect_failures(results_dir, include_controls)
    if not failures:
        return {"status": "no_failures", "runs": runs,
                "message": "No failed predictions from real (non-control) runs. Run model experiments first."}
    sample = stratified_sample(failures, size, seed)
    from trsql.datasets.registry import load_dataset
    qcache = {}
    rows, key = [], []
    for i, p in enumerate(sample, 1):
        ds = p["dataset"]
        if ds not in qcache:
            qcache[ds] = {r["id"]: r for r in load_dataset(cfg, ds)}
        q = qcache[ds][p["question_id"]].get(f"question_{p['language']}")
        aid = f"ann_{i:04d}"
        rows.append({"annotation_id": aid, "dataset": ds, "db_id": p["db_id"], "question_language": p["language"],
                     "question": q, "gold_sql": p["gold_sql"], "predicted_sql": p.get("predicted_sql"),
                     "gold_result_preview": p.get("gold_result_preview"),
                     "predicted_result_preview": p.get("predicted_result_preview"),
                     "execution_error": (f"{p.get('execution_status')}: {p.get('error_message') or ''}"
                                         if p.get("execution_status") != "SUCCESS" else p.get("comparison_reason")),
                     "auto_suggestion": ", ".join(auto_suggest(p)),
                     "primary_error": None, "secondary_errors": None, "root_cause_confidence": None,
                     "annotator_id": None, "annotation_notes": None})
        key.append({"annotation_id": aid, "prediction_id": p["prediction_id"], "question_id": p["question_id"],
                    "experiment_id": p["experiment_id"], "model_name": p["model_name"], "condition": p["_condition"],
                    "difficulty": p["difficulty"], "source_category": p.get("source_category")})
    for n in (1, 2):
        _write_xlsx(ann_dir / f"annotator_{n}.xlsx", rows)
    manifest = {"created": now_iso(), "seed": seed, "target_size": size, "sample_size": len(sample),
                "population_failures": len(failures), "runs": runs, "include_controls": include_controls,
                "policy": "Proportional stratified sampling over (dataset, language, model, difficulty, condition, "
                          "category), largest-remainder allocation, seeded SHA-256 ordering within strata. "
                          "Model and condition are hidden from annotators; see blinding key.",
                "population_by_stratum": dict(Counter(f"{p['dataset']}|{p['language']}|{p['model_name']}|"
                                                      f"{p['_condition']}" for p in failures)),
                "sample_by_stratum": dict(Counter(f"{p['dataset']}|{p['language']}|{p['model_name']}|"
                                                  f"{p['_condition']}" for p in sample))}
    write_json(ann_dir / "annotation_sample_manifest.json", manifest)
    write_csv(ann_dir / "blinding_key.csv", key)
    return {"status": "ok", **manifest}


def _write_xlsx(path: Path, rows: list[dict]) -> None:
    import openpyxl
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "annotations"
    ws.append(ANNOTATION_COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([r.get(c) for c in ANNOTATION_COLUMNS])
    lists = wb.create_sheet("lists")
    for i, lab in enumerate(LABELS, 1):
        lists.cell(row=i, column=1, value=lab)
    for i, c in enumerate(CONFIDENCE, 1):
        lists.cell(row=i, column=2, value=c)
    n = len(rows) + 1
    col = {c: openpyxl.utils.get_column_letter(i) for i, c in enumerate(ANNOTATION_COLUMNS, 1)}
    dv = DataValidation(type="list", formula1=f"=lists!$A$1:$A${len(LABELS)}", allow_blank=True)
    dv.add(f"{col['primary_error']}2:{col['primary_error']}{n}")
    dv2 = DataValidation(type="list", formula1=f"=lists!$B$1:$B${len(CONFIDENCE)}", allow_blank=True)
    dv2.add(f"{col['root_cause_confidence']}2:{col['root_cause_confidence']}{n}")
    ws.add_data_validation(dv)
    ws.add_data_validation(dv2)
    widths = {"question": 50, "gold_sql": 60, "predicted_sql": 60, "gold_result_preview": 35,
              "predicted_result_preview": 35, "execution_error": 30, "annotation_notes": 40, "auto_suggestion": 28}
    for c, w in widths.items():
        ws.column_dimensions[col[c]].width = w
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def read_annotations(path: Path) -> dict[str, dict]:
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    ws = wb["annotations"]
    rows = list(ws.iter_rows(values_only=True))
    header = list(rows[0])
    out = {}
    for vals in rows[1:]:
        d = dict(zip(header, vals))
        if d.get("annotation_id"):
            out[d["annotation_id"]] = d
    wb.close()
    return out


def agreement(path1: Path, path2: Path, out_dir: Path) -> dict:
    a1, a2 = read_annotations(path1), read_annotations(path2)
    ids = sorted(set(a1) & set(a2))
    both, missing, invalid = [], [], []
    for i in ids:
        l1 = (a1[i].get("primary_error") or "").strip()
        l2 = (a2[i].get("primary_error") or "").strip()
        if not l1 or not l2:
            missing.append(i)
            continue
        if l1 not in LABELS or l2 not in LABELS:
            invalid.append({"annotation_id": i, "annotator_1": l1, "annotator_2": l2})
            continue
        if a1[i].get("annotator_id") and a1[i].get("annotator_id") == a2[i].get("annotator_id"):
            invalid.append({"annotation_id": i, "issue": "same annotator_id in both files"})
            continue
        both.append((i, l1, l2))
    k = cohens_kappa([x[1] for x in both], [x[2] for x in both])
    labels = sorted({x[1] for x in both} | {x[2] for x in both})
    confusion = {l1: {l2: sum(1 for x in both if x[1] == l1 and x[2] == l2) for l2 in labels} for l1 in labels}
    disagreements = [{"annotation_id": i, "annotator_1": l1, "annotator_2": l2,
                      "notes_1": a1[i].get("annotation_notes"), "notes_2": a2[i].get("annotation_notes"),
                      "reconciled_label": "", "reconciled_by": "", "reconciliation_notes": ""}
                     for i, l1, l2 in both if l1 != l2]
    # secondary labels: mean Jaccard over items where both annotated
    jac = []
    for i, _, _ in both:
        s1 = {s.strip() for s in str(a1[i].get("secondary_errors") or "").split(",") if s.strip()}
        s2 = {s.strip() for s in str(a2[i].get("secondary_errors") or "").split(",") if s.strip()}
        jac.append(1.0 if not s1 and not s2 else len(s1 & s2) / len(s1 | s2))
    res = {"created": now_iso(), "n_items": len(ids), "n_both_annotated": len(both), "n_missing": len(missing),
           "n_invalid": len(invalid), "invalid": invalid, **k, "n_disagreements": len(disagreements),
           "secondary_mean_jaccard": round(sum(jac) / len(jac), 4) if jac else None,
           "confusion_matrix": confusion,
           "note": "Kappa uses only items with valid primary labels from BOTH annotators; "
                   "missing annotations are excluded, never imputed."}
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "agreement.json", res)
    write_csv(out_dir / "reconciliation.csv", disagreements)
    return res

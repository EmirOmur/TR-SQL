"""Run-level metrics. Denominator = eligible set = expected questions minus the versioned
human exclusion manifest. Invalid SQL, extraction failures, model errors and missing databases
all count as incorrect in EX; they are ALSO reported separately. Incomplete runs are flagged
and must not be presented as final benchmark accuracy."""
from __future__ import annotations

import statistics
from collections import defaultdict
from pathlib import Path

from trsql.database.executor import (MODEL_ERROR, RESULT_LIMIT_EXCEEDED, SCHEMA_ERRORS, SQL_EXTRACTION_ERROR,
                                     SQL_SYNTAX_ERROR, SUCCESS, TIMEOUT, UNSAFE_QUERY, UNSUPPORTED_FUNCTION,
                                     DATABASE_MISSING)
from trsql.utils.io import read_json, read_jsonl


def load_predictions(run_dir: Path) -> dict[str, dict]:
    """Last attempt per question id (append-only log => no duplicate records)."""
    p = Path(run_dir) / "predictions.jsonl"
    out: dict[str, dict] = {}
    if p.exists():
        for rec in read_jsonl(p):
            out[rec["question_id"]] = rec
    return out


def _rate(n, d):
    return None if not d else round(n / d, 4)


def _pct(values, q):
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * q
    f, c = int(k), min(int(k) + 1, len(v) - 1)
    return round(v[f] + (v[c] - v[f]) * (k - f), 2)


def summarize(preds: list[dict]) -> dict:
    n = len(preds)
    correct = sum(1 for p in preds if p.get("execution_correct") is True)
    status = defaultdict(int)
    for p in preds:
        status[p.get("execution_status")] += 1
    lat = [p["inference_latency_ms"] for p in preds if p.get("inference_latency_ms") is not None]

    def em(key):
        vals = [p.get(key) for p in preds if p.get(key) is not None]
        return {"rate": _rate(sum(1 for v in vals if v), len(vals)), "n": len(vals), "n_unavailable": n - len(vals)}

    return {
        "n": n,
        "ex": _rate(correct, n), "ex_correct": correct,
        "ex_colperm": _rate(sum(1 for p in preds if p.get("execution_correct_colperm") is True), n),
        "spider_official_em": em("spider_official_em"),
        "native_structural_em": em("native_structural_em"),
        "native_structural_em_novalue": em("native_structural_em_novalue"),
        "raw_string_match": _rate(sum(1 for p in preds if p.get("raw_string_match")), n),
        "valid_sql_rate": _rate(status[SUCCESS], n),
        "syntax_error_rate": _rate(status[SQL_SYNTAX_ERROR], n),
        "schema_error_rate": _rate(sum(status[s] for s in SCHEMA_ERRORS), n),
        "unsupported_function_rate": _rate(status[UNSUPPORTED_FUNCTION], n),
        "timeout_rate": _rate(status[TIMEOUT], n),
        "unsafe_rate": _rate(status[UNSAFE_QUERY], n),
        "result_limit_rate": _rate(status[RESULT_LIMIT_EXCEEDED], n),
        "extraction_error_rate": _rate(status[SQL_EXTRACTION_ERROR], n),
        "inference_failure_rate": _rate(status[MODEL_ERROR], n),
        "database_missing_rate": _rate(status[DATABASE_MISSING], n),
        "gold_failed": sum(1 for p in preds if p.get("execution_correct") is None
                           and p.get("execution_status") != DATABASE_MISSING),
        "execution_status_counts": {k: v for k, v in status.items() if v},
        "latency_ms": {"mean": round(statistics.mean(lat), 1) if lat else None, "median": _pct(lat, 0.5),
                       "p95": _pct(lat, 0.95), "n": len(lat)},
        "output_tokens_mean": (round(statistics.mean([p["output_tokens"] for p in preds if p.get("output_tokens")]), 1)
                               if any(p.get("output_tokens") for p in preds) else None),
    }


def breakdown(preds: list[dict], key) -> dict:
    groups = defaultdict(list)
    for p in preds:
        vals = key(p)
        for v in (vals if isinstance(vals, list) else [vals]):
            groups[str(v)].append(p)
    return {k: {"n": len(v), "ex": _rate(sum(1 for p in v if p.get("execution_correct") is True), len(v))}
            for k, v in sorted(groups.items())}


def compute_run_metrics(run_dir: Path, cfg: dict | None = None) -> dict:
    run_dir = Path(run_dir)
    meta = read_json(run_dir / "run_meta.json")
    preds = load_predictions(run_dir)
    excluded = {e["id"] for e in (meta.get("exclusions") or {}).get("excluded", [])}
    expected = meta["expected_n"]
    eligible = [p for qid, p in preds.items() if qid not in excluded]
    complete = len(preds) == expected
    s = summarize(eligible)
    return {
        "run_id": meta["run_id"], "dataset": meta["dataset"], "language": meta["language"],
        "prompt_method": meta["prompt_method"], "few_shot_k": meta.get("few_shot_k", 0),
        "model_name": meta["model_name"], "is_control": meta.get("is_control", False),
        "expected_n": expected, "completed_n": len(preds), "coverage": _rate(len(preds), expected),
        "complete": complete, "excluded_n": len(excluded),
        "exclusion_manifest_version": (meta.get("exclusions") or {}).get("version"),
        "eligible_denominator": expected - len(excluded),
        "warning": None if complete else "INCOMPLETE RUN: metrics cover only completed predictions; not final.",
        "overall": s,
        # EX on the full eligible denominator (missing predictions count as incorrect)
        "ex_full_denominator": _rate(s["ex_correct"], expected - len(excluded)),
        "by_difficulty": breakdown(eligible, lambda p: p.get("difficulty")),
        "by_category": breakdown(eligible, lambda p: p.get("source_category")),
        "by_db": breakdown(eligible, lambda p: p.get("db_id")),
        "by_tag": breakdown(eligible, lambda p: p.get("tags") or ["<none>"]),
    }

"""Fixed, deterministic few-shot example pool drawn from Spider TRAIN (never from the test sets).

Pool file: data/few_shot/spider_train_fewshot.jsonl with fields
  id, source, source_index, db_id, question_en, question_tr, gold_sql, hardness,
  translation_status, provenance_checks

`question_tr` for pool examples must be provided/reviewed by humans; drafts are labelled.
Selection for k examples is ALWAYS the first k pool entries (fixed order), independent of the
test question, so that English and Turkish conditions use the same example IDs and SQL.
"""
from __future__ import annotations

import random
import re
from pathlib import Path

from trsql.datasets.converter import _norm_q, sql_template
from trsql.utils.config import resolve_path
from trsql.utils.io import read_json, read_jsonl, write_jsonl

HARDNESS_ORDER = ["easy", "medium", "hard", "medium", "extra"]


def _official():
    from trsql.evaluation.exact_match import load_official
    return load_official()


def build_pool(cfg: dict, benchmark_records: list[dict], seed: int = 42, max_tables: int = 6,
               existing_translations: dict | None = None) -> list[dict]:
    """Deterministically select one example per slot in HARDNESS_ORDER from Spider train."""
    train = read_json(resolve_path(cfg["paths"]["spider_train"]))
    dev_dbs = {r["db_id"] for r in benchmark_records if r["dataset"] == "spider_500"}
    bench_q = {_norm_q(r.get(k)) for r in benchmark_records for k in ("question_en", "question_tr") if r.get(k)}
    bench_t = {sql_template(r["gold_sql"]) for r in benchmark_records if r.get("gold_sql")}
    tables = {t["db_id"]: t for t in read_json(resolve_path(cfg["paths"]["spider_tables"]))}
    official_eval, process_sql = _official()
    evaluator = official_eval.Evaluator()
    db_dir = resolve_path(cfg["paths"]["spider_db_dir"])

    rng = random.Random(seed)
    order = list(range(len(train)))
    rng.shuffle(order)
    pool, used_dbs = [], set()
    want = list(HARDNESS_ORDER)
    for idx in order:
        if not want:
            break
        ex = train[idx]
        db = ex["db_id"]
        if db in dev_dbs or db in used_dbs or len(tables[db]["table_names_original"]) > max_tables:
            continue
        if _norm_q(ex["question"]) in bench_q or sql_template(ex["query"]) in bench_t:
            continue
        try:
            schema = process_sql.Schema(process_sql.get_schema(str(db_dir / db / f"{db}.sqlite")))
            hard = evaluator.eval_hardness(process_sql.get_sql(schema, ex["query"]))
        except Exception:  # noqa: BLE001
            continue
        if hard != want[0]:
            continue
        want.pop(0)
        used_dbs.add(db)
        ex_id = f"spider_train_{idx:04d}"
        tr = (existing_translations or {}).get(ex_id, {})
        pool.append({
            "id": ex_id, "source": "spider/train_spider.json", "source_index": idx, "db_id": db,
            "question_en": ex["question"], "question_tr": tr.get("question_tr"),
            "gold_sql": ex["query"], "hardness": hard,
            "translation_status": tr.get("translation_status", "missing"),
            "translation_note": tr.get("translation_note"),
            "provenance_checks": {"db_not_in_benchmark": True, "question_not_in_benchmark": True,
                                  "sql_template_not_in_benchmark": True, "selection_seed": seed},
        })
    if want:
        raise RuntimeError(f"Could not fill few-shot slots {want}")
    return pool


def load_pool(cfg: dict) -> list[dict]:
    p = resolve_path(cfg["paths"]["few_shot_pool"])
    if not p.exists():
        raise FileNotFoundError(f"{p} missing; run `python -m trsql build-fewshot`")
    return read_jsonl(p)


def select_examples(pool: list[dict], k: int) -> list[dict]:
    if k > len(pool):
        raise ValueError(f"k={k} > pool size {len(pool)}")
    return pool[:k]


def audit_pool(pool: list[dict], benchmark_records: list[dict]) -> list[str]:
    """Return a list of leakage problems (empty list => clean)."""
    problems = []
    bench_ids = {r["id"] for r in benchmark_records}
    bench_q = {_norm_q(r.get(k)) for r in benchmark_records for k in ("question_en", "question_tr") if r.get(k)}
    bench_sql = {re.sub(r"\s+", " ", r["gold_sql"].strip()).lower() for r in benchmark_records if r.get("gold_sql")}
    for ex in pool:
        if ex["id"] in bench_ids:
            problems.append(f"{ex['id']}: id is a benchmark id")
        if "train" not in ex.get("source", ""):
            problems.append(f"{ex['id']}: source is not a training split")
        for k in ("question_en", "question_tr"):
            if ex.get(k) and _norm_q(ex[k]) in bench_q:
                problems.append(f"{ex['id']}: {k} duplicates a benchmark question")
        if re.sub(r"\s+", " ", ex["gold_sql"].strip()).lower() in bench_sql:
            problems.append(f"{ex['id']}: SQL identical to a benchmark gold SQL")
    return problems


def save_pool(cfg: dict, pool: list[dict]) -> Path:
    p = resolve_path(cfg["paths"]["few_shot_pool"])
    write_jsonl(p, pool)
    return p

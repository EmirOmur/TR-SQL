"""Month-1 dataset validation (Phase 2).

Produces:
  results/dataset_validation.json   all checks + per-dataset summary (automated checks only)
  results/dataset_statistics.csv    long-format statistics table
  results/gold_sql_validation.csv   one row per gold query (execution status, row count, flags)
  figures/dataset_difficulty.pdf    difficulty / operation distribution figure

All checks here are AUTOMATED. Human verification is only reported from the metadata the team
recorded (translation_status / reviewer fields); this script never marks anything as verified.
Gold SQL is executed through trsql.database.executor.SafeExecutor (read-only URI connection,
query_only pragma, authorizer, timeout). Nothing is removed or corrected automatically.

Usage:  python scripts/validate_month1.py
"""
from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evaluation" / "official"))

from trsql.database.executor import SafeExecutor  # noqa: E402
from trsql.datasets.validator import static_sql_parse  # noqa: E402
from trsql.utils.repro import now_iso  # noqa: E402

TURKISH_CHARS = set("çÇğĞıİöÖşŞüÜ")
MOJIBAKE = ["Ã", "Ä±", "Å", "Ä", "�", "â€"]
# Small closed-class Turkish function-word / suffix-bearing word list used as a language heuristic.
TR_WORDS = {"ve", "ile", "kaç", "hangi", "olan", "en", "için", "her", "bir", "nedir", "nelerdir", "göre",
            "listele", "toplam", "olarak", "kadar", "daha", "veya", "mi", "mı", "mu", "mü", "hepsini",
            "sayısı", "adı", "adları", "ortalama", "kim", "kimdir", "hangisi", "yılında", "tüm", "arasında"}
EN_WORDS = {"the", "what", "which", "how", "many", "show", "list", "find", "of", "with", "and", "for", "is",
            "are", "return", "give", "who", "number"}
GENERIC_SQL_OPS = {
    "join": r"\bjoin\b", "group_by": r"\bgroup\s+by\b", "having": r"\bhaving\b", "order_by": r"\border\s+by\b",
    "limit": r"\blimit\b", "subquery": r"\(\s*select\b", "union": r"\bunion\b", "intersect": r"\bintersect\b",
    "except": r"\bexcept\b", "like": r"\blike\b", "distinct": r"\bdistinct\b",
    "aggregate": r"\b(count|sum|avg|min|max)\s*\(", "not_in": r"\bnot\s+in\b", "exists": r"\bexists\b",
    "case": r"\bcase\b",
}


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def sql_ops(sql: str) -> list[str]:
    s = (sql or "").lower()
    s = re.sub(r"'(?:[^']|'')*'", "''", s)
    return [k for k, pat in GENERIC_SQL_OPS.items() if re.search(pat, s)]


def lang_score(q: str) -> dict:
    toks = re.findall(r"\w+", (q or "").lower())
    return {"n_tokens": len(toks), "tr_hits": sum(t in TR_WORDS for t in toks),
            "en_hits": sum(t in EN_WORDS for t in toks), "turkish_letters": bool(set(q or "") & TURKISH_CHARS)}


def encoding_issues(text: str | None) -> list[str]:
    if text is None:
        return []
    out = []
    if any(m in text for m in MOJIBAKE):
        out.append("mojibake")
    if unicodedata.normalize("NFC", text) != text:
        out.append("non_nfc")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        out.append("not_utf8_encodable")
    return out


def spider_hardness(sqls: list[tuple[str, str]], tables_json: Path) -> dict:
    """Recompute official Spider hardness with the official evaluator (evaluation/official)."""
    from evaluation import Evaluator  # official Spider evaluation.py
    from process_sql import Schema, get_schema_from_json, get_sql

    tables = {t["db_id"]: t for t in json.loads(tables_json.read_text(encoding="utf-8"))}
    ev = Evaluator()
    out = {}
    for qid, db_id, sql in sqls:
        try:
            schema = Schema(get_schema_from_json_obj(tables[db_id]))
            out[qid] = ev.eval_hardness(get_sql(schema, sql))
        except Exception as e:  # noqa: BLE001
            out[qid] = f"error:{type(e).__name__}"
    return out


def get_schema_from_json_obj(entry: dict) -> dict:
    schema = {}
    names = entry["table_names_original"]
    for i, t in enumerate(names):
        schema[t.lower()] = [str(c).lower() for (ti, c) in entry["column_names_original"] if ti == i]
    return schema


def main() -> int:
    results = ROOT / "results"
    figures = ROOT / "figures"
    results.mkdir(exist_ok=True)
    figures.mkdir(exist_ok=True)
    cfg_src = ROOT / "data" / "turkish" / "spider_500.all_human_verified.jsonl"
    spider_raw = read_jsonl(cfg_src)
    native = read_jsonl(ROOT / "data" / "processed" / "native_200.jsonl")
    dev = json.loads((ROOT / "data" / "spider" / "dev.json").read_text(encoding="utf-8"))
    tables_json = ROOT / "data" / "spider" / "tables.json"
    executor = SafeExecutor(timeout_s=30, max_rows=100_000, isolation="inprocess")
    checks: dict = {"created": now_iso(), "type": "automated_validation",
                    "note": ("All checks are automated. Human verification status is reported from team-recorded "
                             "metadata only and is not established by this script.")}

    # ------------------------------------------------------------------ Spider-500
    sp = {"source_file": str(cfg_src.relative_to(ROOT)).replace("\\", "/"), "n_records": len(spider_raw)}
    ids = Counter(r["id"] for r in spider_raw)
    src_idx = Counter(r["source_index"] for r in spider_raw)
    sp["unique_ids"] = len(ids)
    sp["duplicate_ids"] = [k for k, v in ids.items() if v > 1]
    sp["duplicate_source_indices"] = [k for k, v in src_idx.items() if v > 1]
    sp["missing_question_en"] = [r["id"] for r in spider_raw if not (r.get("question_en") or "").strip()]
    sp["missing_question_tr"] = [r["id"] for r in spider_raw if not (r.get("question_tr") or "").strip()]
    sp["missing_gold_sql"] = [r["id"] for r in spider_raw if not (r.get("gold_sql") or "").strip()]
    db_dir = ROOT / "data" / "spider" / "database"
    sp["db_ids"] = sorted({r["db_id"] for r in spider_raw})
    sp["missing_databases"] = [d for d in sp["db_ids"] if not (db_dir / d / f"{d}.sqlite").is_file()]
    tables_ids = {t["db_id"] for t in json.loads(tables_json.read_text(encoding="utf-8"))}
    sp["db_ids_not_in_tables_json"] = [d for d in sp["db_ids"] if d not in tables_ids]
    mism = []
    for r in spider_raw:
        d = dev[r["source_index"]]
        bad = [f for f, a, b in [("db_id", d["db_id"], r["db_id"]), ("gold_sql", d["query"], r["gold_sql"]),
                                 ("question_en", d["question"], r["question_en"])] if a != b]
        if bad:
            mism.append({"id": r["id"], "fields": bad})
    sp["mismatch_with_original_spider_dev"] = mism
    hard = spider_hardness([(r["id"], r["db_id"], r["gold_sql"]) for r in spider_raw], tables_json)
    sp["difficulty_label_mismatch_vs_official_hardness"] = [
        {"id": r["id"], "stored": r["difficulty"], "recomputed": hard[r["id"]]}
        for r in spider_raw if hard[r["id"]] != r["difficulty"]]
    sp["difficulty_distribution"] = dict(Counter(r["difficulty"] for r in spider_raw))
    sp["expected_difficulty_distribution"] = {"easy": 115, "medium": 225, "hard": 78, "extra": 82}
    sp["difficulty_distribution_matches_expected"] = sp["difficulty_distribution"] == sp["expected_difficulty_distribution"]
    # full-dev hardness, for reference (same evaluator)
    dev_hard = spider_hardness([(str(i), d["db_id"], d["query"]) for i, d in enumerate(dev)], tables_json)
    sp["full_dev_difficulty_distribution"] = dict(Counter(dev_hard.values()))
    sp["translation_status"] = dict(Counter(r.get("translation_status") for r in spider_raw))
    sp["reviewer"] = dict(Counter(r.get("reviewer") for r in spider_raw))
    sp["verification_note"] = ("All 500 Turkish translations were human-verified by Muhammed Emir Ömür (`reviewer`), "
                               "as stated by the authors; a human attestation, separate from the automated checks.")
    sp["human_verification_metadata_present"] = all(
        r.get("translation_status") == "human_verified" and bool(r.get("reviewer")) for r in spider_raw)
    enc = {r["id"]: encoding_issues(r["question_tr"]) + [f"en:{x}" for x in encoding_issues(r["question_en"])]
           for r in spider_raw}
    sp["encoding_issues"] = {k: v for k, v in enc.items() if v}
    sp["tr_questions_with_turkish_letters"] = sum(1 for r in spider_raw if set(r["question_tr"]) & TURKISH_CHARS)
    sp["tr_identical_to_en"] = [r["id"] for r in spider_raw if r["question_tr"].strip() == r["question_en"].strip()]
    dupq = defaultdict(list)
    for r in spider_raw:
        dupq[(r["db_id"], re.sub(r"\s+", " ", r["question_tr"].lower()).strip())].append(r["id"])
    sp["duplicate_tr_questions_same_db"] = [v for v in dupq.values() if len(v) > 1]
    whitespace = [r["id"] for r in spider_raw if "  " in r["question_en"] or r["question_en"] != r["question_en"].strip()]
    sp["whitespace_anomalies_en (from original Spider, kept verbatim)"] = whitespace
    # the file must be valid UTF-8 overall
    try:
        cfg_src.read_bytes().decode("utf-8")
        sp["file_utf8_valid"] = True
    except UnicodeDecodeError:
        sp["file_utf8_valid"] = False

    # ------------------------------------------------------------------ Native-200
    from trsql.utils.config import load_config  # noqa: E402
    nt_cfg = load_config()["datasets"]["native_200"]
    nt = {"source_file": f"{nt_cfg['source']} (sheet '{nt_cfg.get('sheet', 'sorular')}')",
          "dataset_version": nt_cfg.get("version", "1.0"), "n_records": len(native)}
    nids = Counter(r["id"] for r in native)
    nt["unique_ids"] = len(nids)
    nt["duplicate_ids"] = [k for k, v in nids.items() if v > 1]
    nt["missing_question"] = [r["id"] for r in native if not (r.get("question_tr") or "").strip()]
    nt["missing_gold_sql"] = [r["id"] for r in native if not (r.get("gold_sql") or "").strip()]
    nt["db_ids"] = dict(Counter(r["db_id"] for r in native))
    native_db_dir = ROOT / "databases" / "native"
    nt["missing_databases"] = [d for d in nt["db_ids"] if not (native_db_dir / d / f"{d}.sqlite").is_file()]
    nt["n_schemas"] = len(nt["db_ids"])
    nt["schemas_requirement_3_to_4_met_by_question_metadata"] = 3 <= len(nt["db_ids"]) <= 4
    langs = {r["id"]: lang_score(r["question_tr"]) for r in native}
    nt["questions_without_turkish_letters"] = [k for k, v in langs.items() if not v["turkish_letters"]]
    nt["questions_more_english_than_turkish_function_words"] = [
        k for k, v in langs.items() if v["en_hits"] > v["tr_hits"]]
    enc = {r["id"]: encoding_issues(r["question_tr"]) + [f"sql:{x}" for x in encoding_issues(r["gold_sql"])]
           for r in native}
    nt["encoding_issues"] = {k: v for k, v in enc.items() if v}
    # static schema inventory reconstructed from the gold SQL (database files unavailable)
    import sqlglot
    from sqlglot import exp
    tables_by_db: dict[str, set] = defaultdict(set)
    cols_by_db: dict[str, set] = defaultdict(set)
    parse_fail = []
    for r in native:
        try:
            tree = sqlglot.parse_one(r["gold_sql"], read="sqlite")
            for t in tree.find_all(exp.Table):
                tables_by_db[r["db_id"]].add(t.name)
            for c in tree.find_all(exp.Column):
                cols_by_db[r["db_id"]].add(c.name)
        except Exception as e:  # noqa: BLE001
            parse_fail.append({"id": r["id"], "error": f"{type(e).__name__}: {str(e)[:150]}"})
    nt["static_parse_failures"] = parse_fail
    cte_names = set()
    for r in native:
        cte_names |= {m.lower() for m in re.findall(r"(?i)\bwith\s+(\w+)\s+as\s*\(", r["gold_sql"] or "")}
        cte_names |= {m.lower() for m in re.findall(r"(?i),\s*(\w+)\s+as\s*\(", r["gold_sql"] or "")}
    nt["tables_referenced_by_gold_sql"] = {d: sorted(t for t in v if t.lower() not in cte_names)
                                           for d, v in tables_by_db.items()}
    nt["n_distinct_columns_referenced"] = {d: len(v) for d, v in cols_by_db.items()}
    nt["turkish_identifiers"] = {
        d: sorted(t for t in v if set(t) & TURKISH_CHARS) for d, v in tables_by_db.items()}
    nt["n_columns_with_turkish_letters"] = {d: sum(1 for c in v if set(c) & TURKISH_CHARS)
                                            for d, v in cols_by_db.items()}
    # cross-check declared plan_tablolar (authoring metadata) vs tables used by gold SQL
    plan_mismatch = []
    for r in native:
        declared = {t.strip() for t in (r["authoring_metadata"].get("plan_tablolar") or "").split(",") if t.strip()}
        try:
            used = {t.name for t in sqlglot.parse_one(r["gold_sql"], read="sqlite").find_all(exp.Table)}
        except Exception:  # noqa: BLE001
            continue
        used = {u for u in used if u.lower() not in cte_names}
        if declared and not used <= declared:
            plan_mismatch.append({"id": r["id"], "declared": sorted(declared), "used": sorted(used)})
    nt["gold_sql_uses_tables_not_in_declared_plan"] = plan_mismatch
    nt["difficulty_distribution"] = dict(Counter(r["difficulty"] for r in native))
    nt["category_distribution"] = dict(Counter(r["source_category"] for r in native))
    nt["author_distribution"] = dict(Counter(r["source_metadata"].get("author") for r in native))
    nt["second_verifier_recorded"] = sum(1 for r in native if r.get("reviewer"))
    nt["reviewer_distribution"] = dict(Counter(r.get("reviewer") for r in native))
    nt["verification_status_distribution"] = dict(Counter(r.get("verification_status") for r in native))
    nt["reviewer_differs_from_author"] = sum(1 for r in native if r.get("reviewer")
                                             and r["reviewer"] != r["source_metadata"].get("author"))
    nt["verification_note"] = (
        "All 200 questions and their original gold SQL were authored by Ecesu Aracı (`yazan`) and human-verified "
        "by Muhammed Emir Ömür (`dogrulayan`), as stated by the authors. This is a "
        "human attestation recorded in the workbook; the automated checks in this file (execution, parsing, "
        "fidelity) are separate and do not by themselves constitute human verification.")
    nt["sql_operation_coverage"] = dict(Counter(op for r in native for op in sql_ops(r["gold_sql"])))
    nt["tag_distribution"] = dict(Counter(t for r in native for t in r["tags"]).most_common())
    dupn = defaultdict(list)
    for r in native:
        dupn[re.sub(r"\s+", " ", r["question_tr"].lower()).strip()].append(r["id"])
    nt["duplicate_questions"] = [v for v in dupn.values() if len(v) > 1]
    dups = defaultdict(list)
    for r in native:
        dups[(r["db_id"], re.sub(r"\s+", " ", r["gold_sql"].strip().lower()))].append(r["id"])
    nt["identical_gold_sql"] = [v for v in dups.values() if len(v) > 1]
    nt["licenses_and_sources"] = ("Databases rebuilt from İzmir BB (CC BY 4.0) and İBB (İBB Açık Veri Lisansı v1.0, "
                                  "CC BY 4.0 compatible) open data downloaded 2026-12-15; per-file URL, licence, date and "
                                  "SHA-256 in archive/native_snapshot_2026-12-15/SOURCES.csv; construction in "
                                  "databases/native/README.md.")

    # ------------------------------------------------------------------ gold execution
    rows = []
    for r in spider_raw:
        p = db_dir / r["db_id"] / f"{r['db_id']}.sqlite"
        res = executor.execute(p, r["gold_sql"])
        flags = []
        if res.ok and res.row_count == 0:
            flags.append("empty_result")
        rows.append({"dataset": "spider_500", "id": r["id"], "db_id": r["db_id"], "difficulty": r["difficulty"],
                     "execution_status": res.status, "error_type": res.error_type or "",
                     "error_message": (res.error_message or "")[:200], "row_count": res.row_count if res.ok else "",
                     "execution_time_ms": res.execution_time_ms, "flags": ";".join(flags),
                     "sql_operations": ";".join(sql_ops(r["gold_sql"])), "gold_sql": r["gold_sql"]})
    for r in native:
        p = native_db_dir / r["db_id"] / f"{r['db_id']}.sqlite"
        if not p.is_file():
            parse = static_sql_parse(r["gold_sql"])
            rows.append({"dataset": "native_200", "id": r["id"], "db_id": r["db_id"], "difficulty": r["difficulty"],
                         "execution_status": "DATABASE_MISSING", "error_type": "DATABASE_MISSING",
                         "error_message": f"expected {p.relative_to(ROOT)}", "row_count": "",
                         "execution_time_ms": "",
                         "flags": "static_parse_ok" if parse["parse_ok"] else "static_parse_failed",
                         "sql_operations": ";".join(sql_ops(r["gold_sql"])), "gold_sql": r["gold_sql"]})
            continue
        res = executor.execute(p, r["gold_sql"])
        rows.append({"dataset": "native_200", "id": r["id"], "db_id": r["db_id"], "difficulty": r["difficulty"],
                     "execution_status": res.status, "error_type": res.error_type or "",
                     "error_message": (res.error_message or "")[:200], "row_count": res.row_count if res.ok else "",
                     "execution_time_ms": res.execution_time_ms,
                     "flags": "empty_result" if res.ok and res.row_count == 0 else "",
                     "sql_operations": ";".join(sql_ops(r["gold_sql"])), "gold_sql": r["gold_sql"]})
    executor.close()
    with open(results / "gold_sql_validation.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    for name, block in (("spider_500", sp), ("native_200", nt)):
        rr = [x for x in rows if x["dataset"] == name]
        block["gold_execution_status"] = dict(Counter(x["execution_status"] for x in rr))
        block["gold_empty_results"] = [x["id"] for x in rr if "empty_result" in x["flags"]]
        block["gold_errors"] = [{"id": x["id"], "status": x["execution_status"], "msg": x["error_message"]}
                                for x in rr if x["execution_status"] not in ("SUCCESS", "DATABASE_MISSING")]
    sp["sql_operation_coverage"] = dict(Counter(op for r in spider_raw for op in sql_ops(r["gold_sql"])))
    sp["db_distribution"] = dict(Counter(r["db_id"] for r in spider_raw))

    # ------------------------------------------------------------------ verdicts
    sp["checks_passed"] = {
        "exactly_500_unique": sp["n_records"] == 500 and sp["unique_ids"] == 500 and not sp["duplicate_source_indices"],
        "en_and_tr_present": not sp["missing_question_en"] and not sp["missing_question_tr"],
        "gold_sql_present": not sp["missing_gold_sql"],
        "databases_exist": not sp["missing_databases"] and not sp["db_ids_not_in_tables_json"],
        "gold_sql_unchanged_vs_spider_dev": not mism,
        "difficulty_labels_consistent_with_official_evaluator": not sp["difficulty_label_mismatch_vs_official_hardness"],
        "difficulty_distribution_matches_expected": sp["difficulty_distribution_matches_expected"],
        "human_verification_metadata_present": sp["human_verification_metadata_present"],
        "utf8_no_mojibake": sp["file_utf8_valid"] and not sp["encoding_issues"],
        "all_gold_sql_execute": sp["gold_execution_status"] == {"SUCCESS": 500},
    }
    nt["checks_passed"] = {
        "exactly_200_unique": nt["n_records"] == 200 and nt["unique_ids"] == 200,
        "gold_sql_present": not nt["missing_gold_sql"],
        "gold_sql_parses_statically": not nt["static_parse_failures"],
        "3_to_4_schemas": nt["schemas_requirement_3_to_4_met_by_question_metadata"],
        "databases_exist": not nt["missing_databases"],
        "questions_look_turkish": not nt["questions_more_english_than_turkish_function_words"],
        "no_encoding_issues": not nt["encoding_issues"],
        "gold_sql_executed": "SUCCESS" in nt["gold_execution_status"],
        "second_verifier_recorded": nt["second_verifier_recorded"] == 200,
    }
    checks["spider_500"] = sp
    checks["native_200"] = nt
    (results / "dataset_validation.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------ statistics CSV
    stat_rows = []
    for ds, blk, recs in (("spider_500", sp, spider_raw), ("native_200", nt, native)):
        stat_rows.append({"dataset": ds, "dimension": "total", "value": "questions", "count": len(recs)})
        for k, v in blk["difficulty_distribution"].items():
            stat_rows.append({"dataset": ds, "dimension": "difficulty", "value": k, "count": v})
        for k, v in (blk["db_distribution"] if ds == "spider_500" else blk["db_ids"]).items():
            stat_rows.append({"dataset": ds, "dimension": "database", "value": k, "count": v})
        for k, v in blk["sql_operation_coverage"].items():
            stat_rows.append({"dataset": ds, "dimension": "sql_operation", "value": k, "count": v})
        for k, v in blk["gold_execution_status"].items():
            stat_rows.append({"dataset": ds, "dimension": "gold_execution_status", "value": k, "count": v})
        qkey = "question_tr"
        lens = [len(re.findall(r"\w+", r[qkey])) for r in recs]
        stat_rows.append({"dataset": ds, "dimension": "mean_tr_question_tokens", "value": "",
                          "count": round(sum(lens) / len(lens), 2)})
        if ds == "spider_500":
            lens_en = [len(re.findall(r"\w+", r["question_en"])) for r in recs]
            stat_rows.append({"dataset": ds, "dimension": "mean_en_question_tokens", "value": "",
                              "count": round(sum(lens_en) / len(lens_en), 2)})
        else:
            for k, v in blk["category_distribution"].items():
                stat_rows.append({"dataset": ds, "dimension": "category", "value": k, "count": v})
    for k, v in sp["full_dev_difficulty_distribution"].items():
        stat_rows.append({"dataset": "spider_dev_full_1034", "dimension": "difficulty", "value": k, "count": v})
    with open(results / "dataset_statistics.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["dataset", "dimension", "value", "count"])
        w.writeheader()
        w.writerows(stat_rows)

    # ------------------------------------------------------------------ figure
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.4))
        order = ["easy", "medium", "hard", "extra"]
        full = sp["full_dev_difficulty_distribution"]
        sub = sp["difficulty_distribution"]
        x = range(len(order))
        axes[0].bar([i - 0.2 for i in x], [100 * full.get(o, 0) / 1034 for o in order], 0.4, label="Spider dev (1034)",
                    color="#9aa5b1")
        axes[0].bar([i + 0.2 for i in x], [100 * sub.get(o, 0) / 500 for o in order], 0.4, label="TR-SQL subset (500)",
                    color="#2f6db5")
        axes[0].set_xticks(list(x), order)
        axes[0].set_ylabel("% of questions")
        axes[0].legend(fontsize=7, frameon=False)
        axes[0].set_title("Spider difficulty", fontsize=9)
        ops = ["join", "group_by", "order_by", "subquery", "having", "like", "intersect", "except"]
        axes[1].bar([i - 0.2 for i in range(len(ops))],
                    [100 * sp["sql_operation_coverage"].get(o, 0) / 500 for o in ops], 0.4, label="Spider-500",
                    color="#2f6db5")
        axes[1].bar([i + 0.2 for i in range(len(ops))],
                    [100 * nt["sql_operation_coverage"].get(o, 0) / 200 for o in ops], 0.4, label="Native-200",
                    color="#d9822b")
        axes[1].set_xticks(range(len(ops)), ops, rotation=35, fontsize=7)
        axes[1].legend(fontsize=7, frameon=False)
        axes[1].set_title("SQL operations (% of gold queries)", fontsize=9)
        for a in axes:
            a.spines[["top", "right"]].set_visible(False)
            a.tick_params(labelsize=7)
        fig.tight_layout()
        fig.savefig(figures / "dataset_statistics.pdf")
        fig.savefig(figures / "dataset_statistics.png", dpi=200)
    except Exception as e:  # noqa: BLE001
        print("figure failed:", e)

    print(json.dumps({"spider_500": sp["checks_passed"], "native_200": nt["checks_passed"],
                      "spider_gold": sp["gold_execution_status"], "native_gold": nt["gold_execution_status"],
                      "difficulty_mismatches": len(sp["difficulty_label_mismatch_vs_official_hardness"]),
                      "full_dev_hardness": sp["full_dev_difficulty_distribution"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

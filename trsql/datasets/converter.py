"""`prepare` step: convert raw datasets to the common representation, audit them, write manifest."""
from __future__ import annotations

import csv
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from trsql import __version__
from trsql.datasets.loader import load_native_workbook, load_spider_500
from trsql.utils.config import file_sha256, resolve_path, stable_hash
from trsql.utils.io import read_json, write_json, write_jsonl
from trsql.utils.repro import now_iso

MOJIBAKE = ["Ã", "Ä±", "Å", "Ä", "�", "â€"]
TURKISH_CHARS = set("çÇğĞıİöÖşŞüÜ")


def sql_template(sql: str) -> str:
    s = re.sub(r"'(?:[^']|'')*'", "'?'", sql or "")
    s = re.sub(r"\b\d+(?:\.\d+)?\b", "#", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(";").strip()
    s = re.sub(r"\s*([(),=<>])\s*", r"\1", s)
    return s.lower()


def _norm_q(q: str | None) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", q or "")).strip().lower()


def _tokens(q: str | None) -> set[str]:
    return set(re.findall(r"\w+", _norm_q(q)))


def audit_records(records: list[dict], languages: list[str]) -> dict:
    issues: list[dict] = []
    ids = Counter(r["id"] for r in records)
    for k, v in ids.items():
        if v > 1:
            issues.append({"id": k, "severity": "error", "issue": "duplicate_id", "detail": f"{v} occurrences"})
    for r in records:
        for f in ["id", "db_id", "gold_sql"]:
            if not r.get(f):
                issues.append({"id": r["id"], "severity": "error", "issue": f"missing_{f}"})
        for lang in languages:
            q = r.get(f"question_{lang}")
            if not q:
                issues.append({"id": r["id"], "severity": "error", "issue": f"missing_question_{lang}"})
                continue
            if q != q.strip() or "  " in q or "\t" in q:
                issues.append({"id": r["id"], "severity": "warning", "issue": f"whitespace_question_{lang}",
                               "detail": repr(q[:60])})
            if unicodedata.normalize("NFC", q) != q:
                issues.append({"id": r["id"], "severity": "warning", "issue": f"non_nfc_question_{lang}"})
            if any(m in q for m in MOJIBAKE):
                issues.append({"id": r["id"], "severity": "error", "issue": f"mojibake_question_{lang}"})
        sql = r.get("gold_sql") or ""
        if any(m in sql for m in MOJIBAKE):
            issues.append({"id": r["id"], "severity": "error", "issue": "mojibake_gold_sql"})
        if unicodedata.normalize("NFC", sql) != sql:
            issues.append({"id": r["id"], "severity": "warning", "issue": "non_nfc_gold_sql"})
    dup_questions = {}
    for lang in languages:
        groups = defaultdict(list)
        for r in records:
            if r.get(f"question_{lang}"):
                groups[(r["db_id"], _norm_q(r[f"question_{lang}"]))].append(r["id"])
        dups = [v for v in groups.values() if len(v) > 1]
        dup_questions[lang] = dups
        for g in dups:
            issues.append({"id": ",".join(g), "severity": "info", "issue": f"duplicate_question_{lang}",
                           "detail": "same normalized question text on the same database"})
    tmpl = defaultdict(list)
    exact_sql = defaultdict(list)
    for r in records:
        tmpl[(r["db_id"], sql_template(r.get("gold_sql")))].append(r["id"])
        exact_sql[(r["db_id"], re.sub(r"\s+", " ", (r.get("gold_sql") or "").strip()))].append(r["id"])
    template_groups = [v for v in tmpl.values() if len(v) > 1]
    exact_sql_groups = [v for v in exact_sql.values() if len(v) > 1]
    return {
        "n_records": len(records),
        "issues": issues,
        "issue_counts": dict(Counter(i["issue"] for i in issues)),
        "duplicate_questions": dup_questions,
        "identical_gold_sql_groups": exact_sql_groups,
        "similar_sql_template_groups": template_groups,
        "note": "Similar/identical SQL groups are reported only; no question is removed automatically.",
    }


def distributions(records: list[dict]) -> dict:
    return {
        "db_id": dict(sorted(Counter(r["db_id"] for r in records).items())),
        "difficulty": dict(sorted(Counter(r["difficulty"] for r in records).items())),
        "source_category": dict(sorted(Counter(str(r["source_category"]) for r in records).items())),
        "verification_status": dict(Counter(r["verification_status"] for r in records)),
        "translation_status": dict(Counter(str(r.get("translation_status")) for r in records)),
        "tags": dict(Counter(t for r in records for t in r["tags"]).most_common()),
        "with_turkish_chars_tr": sum(1 for r in records if set(r.get("question_tr") or "") & TURKISH_CHARS),
    }


def spider_crosscheck(records: list[dict], spider_dir: Path, review_csv: Path | None) -> list[dict]:
    issues = []
    dev_p = spider_dir / "dev.json"
    if dev_p.exists():
        dev = read_json(dev_p)
        for r in records:
            idx = r["source_metadata"]["source_index"]
            d = dev[idx]
            if d["db_id"] != r["db_id"] or d["query"] != r["gold_sql"] or d["question"] != r["question_en"]:
                issues.append({"id": r["id"], "severity": "error", "issue": "mismatch_with_spider_dev"})
    else:
        issues.append({"id": "-", "severity": "error", "issue": "spider_dev_json_missing"})
    if review_csv and review_csv.exists():
        with open(review_csv, encoding="utf-8-sig") as f:
            rows = {row["id"]: row for row in csv.DictReader(f)}
        for r in records:
            row = rows.get(r["id"])
            if row is None:
                issues.append({"id": r["id"], "severity": "warning", "issue": "missing_in_translation_review_csv"})
            elif (row.get("question_tr") or "") != (r.get("question_tr") or ""):
                issues.append({"id": r["id"], "severity": "info", "issue": "translation_review_csv_differs",
                               "detail": "CSV export is older/different from the JSONL source"})
    return issues


def native_examples_overlap(records: list[dict], examples: list[dict]) -> list[dict]:
    """Detect near-duplicates between the `örnekler` sheet and the 200 test questions."""
    out = []
    for ex in examples:
        et, es = _tokens(ex.get("soru")), sql_template(ex.get("sql"))
        best = None
        for r in records:
            rt = _tokens(r.get("question_tr"))
            jac = len(et & rt) / max(1, len(et | rt))
            same_tmpl = r["db_id"] == ex.get("db_id") and sql_template(r["gold_sql"]) == es
            if best is None or jac > best[1]:
                best = (r["id"], jac, same_tmpl)
            if same_tmpl:
                out.append({"example_id": ex.get("id"), "test_id": r["id"], "jaccard": round(jac, 3),
                            "same_sql_template": True})
        if best and best[1] >= 0.5:
            out.append({"example_id": ex.get("id"), "test_id": best[0], "jaccard": round(best[1], 3),
                        "same_sql_template": best[2]})
    return out


def prepare(cfg: dict) -> dict:
    processed = resolve_path(cfg["paths"]["processed_dir"])
    reports = resolve_path(cfg["paths"]["reports_dir"])
    sp_cfg, nt_cfg = cfg["datasets"]["spider_500"], cfg["datasets"]["native_200"]
    sp_src, nt_src = resolve_path(sp_cfg["source"]), resolve_path(nt_cfg["source"])

    spider = load_spider_500(sp_src)
    native, wb_info = load_native_workbook(nt_src, nt_cfg.get("sheet", "sorular"))

    sp_audit = audit_records(spider, ["en", "tr"])
    sp_audit["issues"] += spider_crosscheck(spider, resolve_path(cfg["paths"]["spider_dir"]),
                                            resolve_path("data/turkish/translation_review_500.csv"))
    nt_audit = audit_records(native, ["tr"])
    overlap = native_examples_overlap(native, wb_info.get("examples", []))
    for o in overlap:
        nt_audit["issues"].append({"id": o["test_id"], "severity": "warning",
                                   "issue": "near_duplicate_of_workbook_example", "detail": o})
    if any(not r["reviewer"] for r in native):
        nt_audit["issues"].append({"id": "*", "severity": "warning", "issue": "no_second_verifier",
                                   "detail": f"`dogrulayan` is empty for {sum(not r['reviewer'] for r in native)} rows: "
                                             "those native items have no recorded human reviewer"})
    for a in (sp_audit, nt_audit):
        a["issue_counts"] = dict(Counter(i["issue"] for i in a["issues"]))

    write_jsonl(processed / "spider_500.jsonl", spider)
    write_jsonl(processed / "native_200.jsonl", native)

    manifest = {
        "dataset_version": None,
        "created": now_iso(),
        "trsql_version": __version__,
        "verified": False,
        "datasets": {
            "spider_500": {
                "source_file": str(sp_src.relative_to(resolve_path("."))).replace("\\", "/"),
                "source_sha256": file_sha256(sp_src),
                "processed_file": "data/processed/spider_500.jsonl",
                "processed_sha256": file_sha256(processed / "spider_500.jsonl"),
                "n_questions": len(spider),
                "expected_n": 500,
                "distributions": distributions(spider),
                "n_databases": len({r["db_id"] for r in spider}),
            },
            "native_200": {
                "source_file": str(nt_src.relative_to(resolve_path("."))).replace("\\", "/"),
                "source_sha256": file_sha256(nt_src),
                "processed_file": "data/processed/native_200.jsonl",
                "processed_sha256": file_sha256(processed / "native_200.jsonl"),
                "n_questions": len(native),
                "expected_n": 200,
                "distributions": distributions(native),
                "n_databases": len({r["db_id"] for r in native}),
                "workbook_sheets": wb_info["sheets"],
                "non_imported_sheets": wb_info["non_imported_sheets"],
                "examples_sheet_rows": wb_info.get("examples_sheet_rows"),
                "spelling_change_rows": wb_info.get("spelling_change_rows"),
                "hidden_authoring_fields": ["plan_hedef", "plan_veri", "plan_tablolar", "plan_ipucu_sql"],
            },
        },
    }
    manifest["dataset_version"] = stable_hash(
        {k: v["processed_sha256"] for k, v in manifest["datasets"].items()}, 12)
    write_json(processed / "dataset_manifest.json", manifest)
    write_json(processed / "native_workbook_examples.json",
               {"source": "örnekler sheet (authoring examples; NOT test questions)",
                "examples": wb_info.get("examples", []), "overlap_with_test": overlap})
    audit = {"spider_500": sp_audit, "native_200": nt_audit, "native_example_overlap": overlap,
             "workbook_instructions": wb_info.get("instructions", [])}
    write_json(reports / "dataset_audit.json", audit)
    _write_audit_md(reports / "dataset_audit.md", manifest, audit)
    return {"manifest": manifest, "audit": audit}


def _write_audit_md(path: Path, manifest: dict, audit: dict) -> None:
    L = ["# Dataset audit", "", f"Generated: {manifest['created']}  ",
         f"Dataset version: `{manifest['dataset_version']}` (verified: **{manifest['verified']}**)", ""]
    for name, info in manifest["datasets"].items():
        a = audit[name]
        d = info["distributions"]
        L += [f"## {name}", "",
              f"* Source: `{info['source_file']}` (sha256 `{info['source_sha256'][:16]}…`)",
              f"* Questions: **{info['n_questions']}** (expected {info['expected_n']})"
              + ("" if info["n_questions"] == info["expected_n"] else "  **DISCREPANCY**"),
              f"* Databases: {info['n_databases']} — {d['db_id']}",
              f"* Difficulty: {d['difficulty']}",
              f"* Category: {d['source_category']}",
              f"* Verification status: {d['verification_status']}",
              f"* Translation status: {d['translation_status']}",
              f"* Turkish questions containing Turkish-specific letters: {d['with_turkish_chars_tr']}",
              "", "### Issue counts", ""]
        if a["issue_counts"]:
            L += [f"| Issue | Count |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in sorted(a["issue_counts"].items())]
        else:
            L.append("No issues detected.")
        L += ["", f"Identical gold SQL groups (same DB): {len(a['identical_gold_sql_groups'])}  ",
              f"Similar SQL-template groups (literals masked, same DB): {len(a['similar_sql_template_groups'])}",
              "", "Groups (first 15): " + "; ".join(",".join(g) for g in a["similar_sql_template_groups"][:15]), ""]
        notable = [i for i in a["issues"] if i["severity"] in ("error", "warning")][:40]
        if notable:
            L += ["### Errors and warnings (first 40)", "", "| id | severity | issue | detail |", "|---|---|---|---|"]
            L += [f"| {i['id']} | {i['severity']} | {i['issue']} | {str(i.get('detail', ''))[:120]} |" for i in notable]
            L.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")

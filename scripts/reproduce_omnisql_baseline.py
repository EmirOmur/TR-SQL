"""Phase 5 - published baseline reproduction.

Target (verified in the paper):
  Li et al., "OmniSQL: Synthesizing High-quality Text-to-SQL Data at Scale", PVLDB 18(11), 2025,
  Table 4 ("Main results on 9 datasets (%)"), row Qwen2.5-Coder-7B-Instruct:
      Spider (dev)  greedy = 73.4   (test-suite accuracy, TS; paper Sec. 6.1.2)
      Spider (test) greedy = 82.2   (execution accuracy, EX)

What this script mirrors from the official OmniSQL code (third_party/OmniSQL @ a66d732):
  * prompt  : `input_prompt_template` of train_and_evaluate/process_dataset.py (read at run time, hash-checked)
  * schema  : obtain_db_details(mode="dev"): every table/column as CREATE TABLE DDL with column
              comments from tables.json, PK/FK constraints, `-- example: [...]` values =
              question-matched DB values (substring-match score > 0.85, top 20) + 2 sampled distinct
              values per column (value_limit_num=2), max 6 values per column, strings truncated to 40.
  * decoding: greedy (temperature 0), max_tokens 2048, single user turn through the chat template.
  * parsing : last ```sql ...``` block (infer.py::parse_response); comments/newlines stripped and
              non-executable SQL replaced by "Error SQL" (evaluate_spider.py).
  * scoring : test-suite-sql-eval/evaluation.py --etype exec  (no --plug_value / --keep_distinct),
              on the original databases (EX) and, if present, on the test-suite databases (TS).

Documented deviations (cannot be removed on this hardware):
  1. Model weights: Ollama `qwen2.5-coder:7b` (= Qwen2.5-Coder-7B-Instruct, GGUF Q4_K_M 4-bit) instead
     of bf16 weights served by vLLM.
  2. Question-matched values: the paper retrieves candidates with a Lucene BM25 index (pyserini, top-10
     per n-gram) before applying the >0.85 substring filter. We apply the same filter to ALL indexed
     values (non-numeric strings of length 1..40) - a superset of BM25 candidates - and break ties by
     (score, length, table/column order) instead of BM25 rank.

Usage:
  python scripts/reproduce_omnisql_baseline.py --split dev  [--limit N] [--model qwen2.5-coder:7b]
  python scripts/reproduce_omnisql_baseline.py --split dev --score-only
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import hashlib
import re
import sqlite3
import subprocess
import sys
import time
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from trsql.utils.repro import now_iso, system_info  # noqa: E402

TS_EVAL = ROOT / "third_party" / "test-suite-sql-eval"
TS_DB = ROOT / "data" / "spider" / "test_suite_database"
OUT = ROOT / "results" / "baseline_reproduction"

# ---------------------------------------------------------------- OmniSQL prompt template
# The OmniSQL code repository states no licence, so its prompt text is NOT copied into this repository.
# It is read at run time from the pinned upstream checkout (third_party/OmniSQL @ a66d732, see README) and
# checked against the SHA-256 of the template used for the reported results.
OMNISQL_TEMPLATE_SHA256 = "5bf5fb780def3f2687808eb68ec3b8212821b8e266e9aac2ee8ed3fcb72405cf"
INPUT_PROMPT_TEMPLATE = None  # set by _load_upstream()


SQL_RESERVED_WORDS = None  # loaded from the OmniSQL source file to stay verbatim
SPECIAL_CHARS_PATTERN = re.compile(r'[^a-zA-Z0-9_]')


def _load_reserved():
    global SQL_RESERVED_WORDS, INPUT_PROMPT_TEMPLATE
    src = (ROOT / "third_party" / "OmniSQL" / "train_and_evaluate" / "process_dataset.py").read_text(encoding="utf-8")
    t = re.search(r"input_prompt_template = \'\'\'(.*?)\'\'\'", src, re.S).group(1)
    if hashlib.sha256(t.encode()).hexdigest() != OMNISQL_TEMPLATE_SHA256:
        raise SystemExit("third_party/OmniSQL prompt template differs from the pinned commit a66d732")
    INPUT_PROMPT_TEMPLATE = t
    m = re.search(r"SQL_RESERVED_WORDS = (\{.*?\})\n", src, re.S)
    SQL_RESERVED_WORDS = eval(m.group(1))  # noqa: S307 - literal set from pinned upstream source


def format_identifier(identifier):
    if identifier.upper() in SQL_RESERVED_WORDS or SPECIAL_CHARS_PATTERN.search(identifier):
        return f'`{identifier}`'
    return identifier


def sample_table_values(db_file, table_names, limit_num):
    out = {}
    con = sqlite3.connect(Path(db_file).resolve().as_uri() + "?mode=ro", uri=True)
    con.text_factory = lambda b: b.decode(errors="ignore")
    cur = con.cursor()
    for t in table_names:
        cur.execute(f"PRAGMA table_info(`{t}`);")
        for c in [col[1] for col in cur.fetchall()]:
            cur.execute(f"SELECT `{c}` FROM (SELECT DISTINCT `{c}` FROM `{t}` WHERE `{c}` IS NOT NULL and `{c}` != '') "
                        f"AS unique_values LIMIT {limit_num};")
            vals = [v[0] for v in cur.fetchall()]
            vals = [v[:40] if isinstance(v, str) else v for v in vals]
            if vals:
                out[f"{t}.{c}".lower()] = vals
    con.close()
    return out


def _is_number(s):
    try:
        float(s)
        return True
    except ValueError:
        return False


def content_index(db_file):
    """Same value universe as OmniSQL build_contents_index.py: distinct non-numeric strings, len 1..40."""
    con = sqlite3.connect(Path(db_file).resolve().as_uri() + "?mode=ro", uri=True)
    con.text_factory = lambda b: b.decode(errors="ignore")
    cur = con.cursor()
    items = []
    for (t,) in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        if t == "sqlite_sequence":
            continue
        cols = [r[0] for r in cur.execute(f"SELECT name FROM PRAGMA_TABLE_INFO('{t}')").fetchall()]
        for c in cols:
            try:
                rows = cur.execute(f"SELECT DISTINCT `{c}` FROM `{t}` WHERE `{c}` IS NOT NULL;").fetchall()
            except sqlite3.Error:
                continue
            for r in rows:
                v = r[0]
                if isinstance(v, str) and not _is_number(v) and 0 < len(v) <= 40:
                    items.append((t, c, v))
    con.close()
    return items


def substring_match_pct(query, target):
    """Equivalent to OmniSQL calculate_substring_match_percentage (longest substring of query in target)."""
    q, t = query.lower(), target.lower()
    n = len(q)
    for L in range(n, 0, -1):
        for i in range(0, n - L + 1):
            if q[i:i + L] in t:
                return L / n
    return 0.0


def relevant_values(index, question):
    hits = []
    ql = question.lower()
    for idx, (t, c, v) in enumerate(index):
        need = math.floor(0.85 * len(v)) + 1  # score > 0.85  <=>  L >= floor(0.85 n)+1
        vl = v.lower()
        if not any(vl[i:i + need] in ql for i in range(0, len(vl) - need + 1)):
            continue
        s = substring_match_pct(v, question)
        if s > 0.85:
            hits.append({"tc": f"{t}.{c}".lower(), "v": v, "score": s, "index": idx})
    hits = sorted(hits, key=lambda x: (x["score"], len(x["v"]), x["index"]), reverse=True)[:20]
    out = {}
    for h in hits:
        out.setdefault(h["tc"], []).append(h["v"])
    return out


def db_details(db_info, sampled, relevant):
    details = []
    for ti, table_name in enumerate(db_info["table_names_original"]):
        cols, pks, fks = [], [], []
        for ci, ((tj, cname), (_, ccomment), ctype) in enumerate(zip(
                db_info["column_names_original"], db_info["column_names"], db_info["column_types"])):
            if tj != ti:
                continue
            key = f"{table_name}.{cname}".lower()
            vals = list(relevant.get(key, [])) + list(sampled.get(key, []))
            vals = list(dict.fromkeys(vals))[:6]
            if cname.lower() in [ccomment.lower(), ccomment.lower().replace(" ", "_"),
                                 ccomment.lower().replace(" ", "")] or ccomment.strip() == "":
                info = f'    {format_identifier(cname)} {ctype},'
                if vals:
                    info += f" -- example: {vals}"
            else:
                info = f'    {format_identifier(cname)} {ctype}, -- {ccomment}'
                if vals:
                    info += f", example: {vals}"
            cols.append(info)
            for pk in db_info["primary_keys"]:
                if (isinstance(pk, int) and ci == pk) or (isinstance(pk, list) and ci in pk):
                    pks.append(cname)
            for s, tgt in db_info["foreign_keys"]:
                if ci == s:
                    st = db_info["table_names_original"][db_info["column_names_original"][s][0]]
                    sc = db_info["column_names_original"][s][1]
                    tt = db_info["table_names_original"][db_info["column_names_original"][tgt][0]]
                    tc = db_info["column_names_original"][tgt][1]
                    fks.append(f'    CONSTRAINT fk_{st.lower().replace(" ", "_")}_{sc.lower().replace(" ", "_")} '
                               f'FOREIGN KEY ({format_identifier(sc)}) REFERENCES {format_identifier(tt)} '
                               f'({format_identifier(tc)}),')
        if cols:
            pks = list(OrderedDict.fromkeys(pks))
            pk_info = ['    PRIMARY KEY (' + ', '.join(format_identifier(c) for c in pks) + '),'] if pks else []
            fks = list(OrderedDict.fromkeys(fks))
            ddl = f'CREATE TABLE {format_identifier(table_name)} (\n' + "\n".join(cols + pk_info + fks)
            if ddl.endswith(","):
                ddl = ddl[:-1]
            details.append(ddl + "\n);")
    return "\n\n".join(details)


def parse_response(response):  # verbatim logic of OmniSQL infer.py::parse_response
    blocks = re.findall(r"```sql\s*(.*?)\s*```", response or "", re.DOTALL)
    return blocks[-1].strip() if blocks else ""


def format_sql(sql):  # verbatim logic of OmniSQL evaluate_spider.py::format_sql
    sql = sql.strip()
    sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)
    sql = re.sub(r'--.*$', '', sql, flags=re.MULTILINE)
    sql = sql.replace("\n", " ").replace("\t", " ").strip()
    return sql if sql else "Error SQL"


def is_valid(db_file, sql, timeout=10):
    """OmniSQL mark_invalid_sqls: a prediction that fails to execute becomes 'Error SQL'."""
    from trsql.database.executor import SafeExecutor
    with SafeExecutor(timeout_s=timeout, max_rows=10**7) as ex:
        return ex.execute(db_file, sql).ok


# ---------------------------------------------------------------- pipeline
def build_prompts(split, question_override=None):
    _load_reserved()
    sp = ROOT / "data" / "spider"
    data = json.loads((sp / ("dev.json" if split == "dev" else "test.json")).read_text(encoding="utf-8"))
    tables = json.loads((sp / ("tables.json" if split == "dev" else "test_tables.json")).read_text(encoding="utf-8"))
    db_root = sp / ("database" if split == "dev" else "test_database")
    infos = {t["db_id"]: t for t in tables}
    random.seed(42)
    cache_s, cache_i, prompts = {}, {}, []
    for i, d in enumerate(data):
        dbf = db_root / d["db_id"] / f"{d['db_id']}.sqlite"
        if d["db_id"] not in cache_s:
            cache_s[d["db_id"]] = sample_table_values(dbf, infos[d["db_id"]]["table_names_original"], 2)
            cache_i[d["db_id"]] = content_index(dbf)
        if question_override is not None and i not in question_override:
            continue
        q = question_override[i] if question_override is not None else d["question"]
        rel = relevant_values(cache_i[d["db_id"]], q)
        text = INPUT_PROMPT_TEMPLATE.format(db_engine="SQLite",
                                            db_details=db_details(infos[d["db_id"]], cache_s[d["db_id"]], rel),
                                            question=q)
        prompts.append({"idx": i, "db_id": d["db_id"], "question": q, "prompt": text})
    return prompts, db_root


def generate(prompts, out_jsonl, model, base_url, max_tokens, num_ctx):
    import requests
    done = set()
    if out_jsonl.exists():
        done = {json.loads(l)["idx"] for l in out_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()}
    todo = [p for p in prompts if p["idx"] not in done]
    t0 = time.perf_counter()
    for n, p in enumerate(todo, 1):
        payload = {"model": model, "messages": [{"role": "user", "content": p["prompt"]}], "stream": False,
                   "options": {"temperature": 0.0, "top_k": 1, "seed": 42, "num_predict": max_tokens,
                               "num_ctx": num_ctx}, "keep_alive": "30m"}
        for attempt in range(3):
            t = time.perf_counter()
            try:
                r = requests.post(base_url + "/api/chat", json=payload, timeout=900)
                r.raise_for_status()
                data = r.json()
                break
            except Exception as e:  # noqa: BLE001 - infrastructure retry only
                data = {"error": f"{type(e).__name__}: {e}"}
                time.sleep(2 ** attempt)
        rec = {"idx": p["idx"], "db_id": p["db_id"], "response": (data.get("message") or {}).get("content"),
               "error": data.get("error"), "latency_ms": round((time.perf_counter() - t) * 1000, 1),
               "prompt_tokens": data.get("prompt_eval_count"), "output_tokens": data.get("eval_count"),
               "done_reason": data.get("done_reason")}
        with open(out_jsonl, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if n % 10 == 0 or n == len(todo):
            el = time.perf_counter() - t0
            print(f"{n}/{len(todo)} elapsed {el:.0f}s eta {el / n * (len(todo) - n):.0f}s", flush=True)


def run_ts_eval(gold_file, pred_file, db_dir, table_file, log_file):
    py = sys.executable
    # Official evaluator run through scripts/ts_eval_safe.py: same arguments, same scoring code and output, but
    # no per-query asyncio event loop (Windows port exhaustion -> hangs), an enforced 60 s per-query timeout,
    # and a shared per-query checkpoint cache. Timed-out queries are listed in <log>.timeouts.csv.
    cmd = [py, "-u", str(ROOT / "scripts" / "ts_eval_safe.py"),
           "--cache", str(ROOT / "results" / "ts_eval_exec_cache.sqlite"),
           "--timeouts", str(log_file) + ".timeouts.csv",
           "--gold", str(Path(gold_file).resolve()), "--pred", str(Path(pred_file).resolve()),
           "--db", str(Path(db_dir).resolve()), "--table", str(Path(table_file).resolve()), "--etype", "exec"]
    # Cache: the official evaluator is deterministic, so an identical (gold, pred, db, tables) input reuses
    # the saved output instead of re-running it (on Windows a re-run occasionally stalls).
    import hashlib
    key = hashlib.sha256("\0".join([Path(gold_file).read_text(encoding="utf-8"), Path(pred_file).read_text(encoding="utf-8"),
                                    str(db_dir), str(table_file), "ts_eval_safe-v1"]).encode("utf-8")).hexdigest()
    key_file = Path(str(log_file) + ".inputs.sha256")
    stdout = None
    if key_file.exists() and key_file.read_text().strip() == key and Path(log_file).exists():
        stdout = Path(log_file).read_text(encoding="utf-8")
    if stdout is None or "execution" not in stdout:
        # A normal run takes 1-3 min; on Windows the evaluator occasionally hangs with no CPU use, so retry.
        for attempt in range(1, 4):
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, cwd=str(TS_EVAL), encoding="utf-8",
                                     errors="replace", timeout=int(os.environ.get("TS_EVAL_TIMEOUT", "480")))
                break
            except subprocess.TimeoutExpired:
                print(f"official evaluator timed out (attempt {attempt}/3): {pred_file}", file=sys.stderr)
        else:
            raise RuntimeError(f"official evaluator timed out 3 times on {pred_file}")
        Path(log_file).write_text(" ".join(cmd) + "\n\n" + res.stdout + "\n" + res.stderr, encoding="utf-8")
        key_file.write_text(key)
        stdout, stderr = res.stdout, res.stderr
    else:
        stderr = ""
    lines = stdout.strip().splitlines()
    scores = {}
    for line in lines:
        if line.strip().startswith("count"):
            scores["count"] = line.split()[1:]
        if line.strip().startswith("execution"):
            scores["execution"] = [float(x) for x in line.split()[1:]]
    if "execution" not in scores:
        raise RuntimeError(f"evaluation failed, see {log_file}\n{stderr[-2000:]}")
    levels = ["easy", "medium", "hard", "extra", "all"]
    return {lv: v for lv, v in zip(levels, scores["execution"])}, {lv: int(v) for lv, v in zip(levels, scores["count"])}


def score(split, prompts, db_root, gen_jsonl, tag, limit, model=None):
    sp = ROOT / "data" / "spider"
    gens = {}
    for l in gen_jsonl.read_text(encoding="utf-8").splitlines():
        if l.strip():
            g = json.loads(l)
            gens[g["idx"]] = g
    n = len(prompts)
    missing = [p["idx"] for p in prompts if p["idx"] not in gens]
    if missing:
        raise SystemExit(f"{len(missing)} generations missing; finish generation first")
    preds, n_err, n_nosql = [], 0, 0
    for p in prompts:
        g = gens[p["idx"]]
        raw = parse_response(g.get("response") or "")
        if not raw:
            n_nosql += 1
        sql = format_sql(raw)
        if sql != "Error SQL" and not is_valid(db_root / p["db_id"] / f"{p['db_id']}.sqlite", sql):
            sql, n_err = "Error SQL", n_err + 1
        preds.append(sql)
    pred_file = OUT / f"{tag}_pred.sql"
    pred_file.write_text("\n".join(preds) + "\n", encoding="utf-8")
    gold_src = sp / ("dev_gold.sql" if split == "dev" else "test_gold.sql")
    gold_lines = gold_src.read_text(encoding="utf-8").splitlines()[:n]
    gold_file = OUT / f"{tag}_gold.sql"
    gold_file.write_text("\n".join(gold_lines) + "\n", encoding="utf-8")
    table_file = sp / ("tables.json" if split == "dev" else "test_tables.json")
    ex, counts = run_ts_eval(gold_file, pred_file, db_root, table_file, OUT / f"{tag}_eval_EX.log")
    ts = None
    if split == "dev" and TS_DB.is_dir() and any(TS_DB.iterdir()):
        ts, _ = run_ts_eval(gold_file, pred_file, TS_DB, table_file, OUT / f"{tag}_eval_TS.log")
    lat = sorted(g["latency_ms"] for g in gens.values())
    published = {"dev": {"metric": "TS", "value": 73.4}, "test": {"metric": "EX", "value": 82.2}}[split]
    repro = (ts["all"] if ts else None) if published["metric"] == "TS" else ex["all"]
    if repro is not None:
        repro *= 100
    metrics = {
        "created": now_iso(), "split": split, "n": n, "full_split": limit is None,
        "paper": "Li et al., OmniSQL, PVLDB 18(11), 2025, Table 4", "model_published": "Qwen2.5-Coder-7B-Instruct (bf16, vLLM)",
        "model_reproduced": f"Ollama {model} (Qwen2.5-Coder-7B-Instruct, GGUF Q4_K_M)",
        "published": published, "reproduced_value": repro,
        "absolute_deviation": None if repro is None else round(abs(repro - published["value"]), 2),
        "relative_deviation_pct": None if repro is None else round(abs(repro - published["value"]) / published["value"] * 100, 2),
        "EX_original_db": {k: round(v * 100, 2) for k, v in ex.items()},
        "TS_test_suite_db": None if ts is None else {k: round(v * 100, 2) for k, v in ts.items()},
        "counts_by_hardness": counts,
        "no_sql_block": n_nosql, "non_executable_marked_error": n_err,
        "truncated_generations": sum(1 for g in gens.values() if g.get("done_reason") == "length"),
        "infra_errors": sum(1 for g in gens.values() if g.get("error")),
        "latency_ms": {"mean": round(sum(lat) / len(lat), 1), "median": lat[len(lat) // 2]},
        "output_tokens_mean": round(sum(g.get("output_tokens") or 0 for g in gens.values()) / n, 1),
    }
    (OUT / f"{tag}_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))
    return metrics


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--model", default="qwen2.5-coder:7b")
    ap.add_argument("--base-url", default=os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--score-only", action="store_true")
    ap.add_argument("--spider500-tr", action="store_true",
                    help="secondary protocol: same OmniSQL prompt, Turkish questions of Spider-500 (dev subset)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.spider500_tr:
        recs = [json.loads(l) for l in (ROOT / "data" / "turkish" / "spider_500.all_human_verified.jsonl")
                .read_text(encoding="utf-8").splitlines() if l.strip()]
        override = {r["source_index"]: r["question_tr"] for r in recs}
        prompts, db_root = build_prompts("dev", override)
        tag = "omnisql_prompt_spider500_tr"
        with open(OUT / f"{tag}_prompts.jsonl", "w", encoding="utf-8") as f:
            for p in prompts:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        gen_jsonl = OUT / f"{tag}_generations.jsonl"
        generate(prompts, gen_jsonl, a.model, a.base_url, a.max_tokens, a.num_ctx)
        gens = {json.loads(l)["idx"]: json.loads(l) for l in gen_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()}
        preds = []
        for p in prompts:  # prompts are in source_index order = Spider-500 id order
            sql = format_sql(parse_response(gens[p["idx"]].get("response") or ""))
            if sql != "Error SQL" and not is_valid(db_root / p["db_id"] / f"{p['db_id']}.sqlite", sql):
                sql = "Error SQL"
            preds.append(sql)
        (OUT / f"{tag}_pred.sql").write_text("\n".join(preds) + "\n", encoding="utf-8")
        print(f"wrote {OUT / (tag + '_pred.sql')} ({len(preds)} predictions); scored by scripts/analyze_month1.py")
        return
    tag = f"omnisql_qwen25coder7b_q4km_spider_{a.split}" + (f"_first{a.limit}" if a.limit else "")
    prompts, db_root = build_prompts(a.split)
    if a.limit:
        prompts = prompts[: a.limit]
    with open(OUT / f"{tag}_prompts.jsonl", "w", encoding="utf-8") as f:
        for p in prompts:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    gen_jsonl = OUT / f"{tag}_generations.jsonl"
    cfg = {"created": now_iso(), "split": a.split, "model": a.model, "base_url": a.base_url,
           "decoding": {"temperature": 0.0, "top_k": 1, "seed": 42, "num_predict": a.max_tokens, "num_ctx": a.num_ctx},
           "prompt_template": "OmniSQL process_dataset.py input_prompt_template (verbatim)",
           "omnisql_commit": "a66d732010c89fac4353488d1c59e0b06f92b742",
           "test_suite_eval_commit": "e97acc546ecbee8fa27fa8dbf025ef61493a876c",
           "n_prompts": len(prompts), "environment": system_info()}
    if not a.score_only:
        import requests
        try:
            cfg["ollama_model"] = next((m for m in requests.get(a.base_url + "/api/tags", timeout=10).json()["models"]
                                        if m["name"] == a.model), None)
            cfg["ollama_version"] = requests.get(a.base_url + "/api/version", timeout=10).json()
        except Exception as e:  # noqa: BLE001
            cfg["ollama_error"] = str(e)
        (OUT / f"{tag}_config.json").write_text(json.dumps(cfg, indent=2, default=str), encoding="utf-8")
        generate(prompts, gen_jsonl, a.model, a.base_url, a.max_tokens, a.num_ctx)
    score(a.split, prompts, db_root, gen_jsonl, tag, a.limit, a.model)


if __name__ == "__main__":
    main()

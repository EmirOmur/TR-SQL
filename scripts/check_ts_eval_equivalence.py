"""Check that scripts/ts_eval_safe.py reproduces the official evaluator's scores on every evaluation the
official evaluator completed (saved prediction files only; no LLM inference). Writes
results/ts_eval_equivalence.json.

    python scripts/check_ts_eval_equivalence.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import reproduce_omnisql_baseline as R  # noqa: E402

SP = ROOT / "data" / "spider"
S5 = ROOT / "results" / "ts_eval_spider500"
BR = ROOT / "results" / "baseline_reproduction"
OUT = ROOT / "results" / "ts_eval_equivalence"
TABLES = SP / "tables.json"

# (name, gold, pred, db, official log written by the unmodified official evaluator)
CASES = [
    ("spider500_EX_en", S5 / "gold.sql", S5 / "pred_en.sql", SP / "database", S5 / "eval_EX_en.log"),
    ("spider500_TS_en", S5 / "gold.sql", S5 / "pred_en.sql", R.TS_DB, S5 / "eval_TS_en.log"),
    ("spider500_EX_tr", S5 / "gold.sql", S5 / "pred_tr.sql", SP / "database", S5 / "eval_EX_tr.log"),
    ("spider500_TS_tr", S5 / "gold.sql", S5 / "pred_tr.sql", R.TS_DB, S5 / "eval_TS_tr.log"),
    ("spider500_EX_en_omnisql", S5 / "gold.sql", S5 / "pred_en_omnisql_prompt.sql", SP / "database",
     S5 / "eval_EX_en_omnisql.log"),
    ("spider500_TS_en_omnisql", S5 / "gold.sql", S5 / "pred_en_omnisql_prompt.sql", R.TS_DB,
     S5 / "eval_TS_en_omnisql.log"),
    ("baseline_dev1034_EX", BR / "omnisql_qwen25coder7b_q4km_spider_dev_gold.sql",
     BR / "omnisql_qwen25coder7b_q4km_spider_dev_pred.sql", SP / "database",
     BR / "omnisql_qwen25coder7b_q4km_spider_dev_eval_EX.log"),
    ("baseline_dev1034_TS", BR / "omnisql_qwen25coder7b_q4km_spider_dev_gold.sql",
     BR / "omnisql_qwen25coder7b_q4km_spider_dev_pred.sql", R.TS_DB,
     BR / "omnisql_qwen25coder7b_q4km_spider_dev_eval_TS.log"),
]


def parse(log: Path):
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("execution"):
            return [float(x) for x in line.split()[1:]]
    return None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, gold, pred, db, official_log in CASES:
        official = parse(official_log) if official_log.exists() else None
        if official is None:
            rows.append({"case": name, "status": "no completed official log"})
            continue
        # the official log's first line records the command; make sure it scored the same prediction file
        first = official_log.read_text(encoding="utf-8", errors="replace").splitlines()[0]
        same_input = Path(re.search(r"--pred (\S+)", first).group(1)).name == pred.name
        scores, _ = R.run_ts_eval(gold, pred, db, TABLES, OUT / f"{name}.log")
        safe = [scores[k] for k in ("easy", "medium", "hard", "extra", "all")]
        tpath = OUT / f"{name}.log.timeouts.csv"
        n_to = max(0, len(tpath.read_text(encoding="utf-8").splitlines()) - 1) if tpath.exists() else 0
        rows.append({"case": name, "official": official, "safe": safe, "identical": official == safe,
                     "official_log": str(official_log.relative_to(ROOT)), "official_input_matches": same_input,
                     "timeouts_in_safe_run": n_to})
        print(name, "official", official, "safe", safe, "IDENTICAL" if official == safe else "DIFFERENT",
              f"timeouts={n_to}", flush=True)
    (ROOT / "results" / "ts_eval_equivalence.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

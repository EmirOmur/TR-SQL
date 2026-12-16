# MONTH1_AUDIT — Repository audit (Phase 1)

Audit date: 2026-12-15. Scope: the full working tree of `tr_sql_starter/` **before** Month-1
completion work began. A copy of every file modified during Month-1 work was first saved under
`backups/2026-12-15_pre_month1/` (processed data, reports, `configs/default.yaml`,
`trsql/datasets/loader.py`).

## 1. Inventory

| Component | Found | Path / evidence |
|---|---|---|
| Spider 1.0 release (dev, train, test, tables, gold) | yes | `data/spider/{dev.json, train_spider.json, train_others.json, test.json, tables.json, test_tables.json, *_gold.sql}` |
| Spider SQLite databases | yes, 166 dev/train DBs + 206 test DBs | `data/spider/database/`, `data/spider/test_database/` |
| Spider test-suite (distilled) databases | **no** | not in repo (downloaded during Month-1, see §4) |
| Spider-500 EN/TR, human-verified | yes | `data/turkish/spider_500.all_human_verified.jsonl` (500 rows, `translation_status=human_verified`, `reviewer=human`) |
| Earlier translation snapshots | yes (kept untouched) | `data/turkish/spider_500.{before_review,before_corrections,before_encoding_fix}.jsonl`, `*.bak`, `translation_review_500.csv`, `review_first_20.csv` |
| Native-200 questions + gold SQL | yes | `data/raw/native/sorular (4).xlsx` (sheet `sorular`, 200 rows, 14 columns; sheet `imla_değişiklikleri`) |
| Native SQLite databases (`izmir_ulasim`, `izmir_ilce`, `istanbul_rayli`) | **no** | expected at `databases/native/<db>/<db>.sqlite`; not found anywhere under the user profile |
| Native data-source / licence documentation | **no** | no source URLs, retrieval dates or licences in the repo |
| Processed common-format datasets | yes (stale metadata) | `data/processed/{spider_500,native_200}.jsonl`, `dataset_manifest.json` |
| Evaluation package | yes | `trsql/` (prompting, Ollama/OpenAI/HF adapters, safe executor, comparator, official Spider EM, metrics, runner, analysis) |
| Official Spider evaluator (EM + hardness) | yes | `evaluation/official/{evaluation.py, process_sql.py}` (taoyds/spider) |
| Spider test-suite evaluator | **no** | cloned during Month-1 to `third_party/test-suite-sql-eval` |
| Legacy smoke evaluator | yes | `evaluation/sqlite_eval.py`, `tests/test_sqlite_eval.py` (1 test) |
| Model configs | yes | `configs/models/*.yaml` (qwen3_8b, llama31_8b, gemma3_12b, …: candidates only) |
| Experiment configs | yes | `configs/experiments/*.yaml` |
| Few-shot pool | yes | `data/few_shot/spider_train_fewshot.jsonl`, `translations_tr.json` |
| Existing results | controls only | `results/runs/{oracle_full,pilot}__*` (oracle + negative-control sanity runs; **no LLM results**) |
| Dataset audit / validation reports | yes (stale) | `reports/dataset_audit.md`, `reports/dataset_statistics.md`, `reports/dataset_validation.{csv,json}` |
| Turkish SQLite semantics measurement | yes | `reports/turkish_sql_semantics.md` (SQLite 3.51.2) |
| Literature review | **no** | — |
| Baseline reproduction | **no** | — |
| Progress report (LaTeX/PDF) | **no** | — |
| Git repository | **no** | directory is not a git repository |
| Python environment | yes | conda env `p7-trsql` (Python 3.11.15, SQLite 3.51.2, sqlglot, openpyxl, matplotlib) |
| Local LLM runtime | yes, no models | Ollama 0.40.22, model store empty |
| Hardware | | Intel laptop, NVIDIA RTX 4060 Laptop GPU 8 GB, 15.6 GB RAM, Windows 11 Pro |

## 2. Status by Month-1 task (before this work)

### Completed (with evidence)
* **500 Spider dev questions selected, EN+TR, human verified** — `data/turkish/spider_500.all_human_verified.jsonl`:
  500 unique ids, all `translation_status=human_verified`, `reviewer=human`; difficulty
  easy 115 / medium 225 / hard 78 / extra 82.
* **200 native Turkish questions with gold SQL over 3 schemas** — `data/raw/native/sorular (4).xlsx`.
* **Safe, read-only execution evaluator with prediction-level logging** — `trsql/database/executor.py`,
  `trsql/database/comparator.py`, `trsql/evaluation/{runner,metrics,extract,exact_match}.py`.
* **Measured Turkish case-folding behaviour of SQLite** — `reports/turkish_sql_semantics.md`.
* **Evaluator sanity controls** — oracle run = 100% EX, negative control = 0% (`results/runs/oracle_full__*`).

### Partially completed
* **Dataset processing/validation** — pipeline exists, but `configs/default.yaml` pointed to
  `data/turkish/spider_500.jsonl`, a file that no longer exists; the processed file carried
  outdated `translation_status` (`draft`/`needs_review`) and `verification_status=unverified`
  for all 500 Spider items although the source file records `human_verified`. The loader only
  recognised the status string `reviewed`.
* **Evaluator tests** — only one smoke test of the legacy evaluator.

### Missing
* Native databases (blocker), data-source/licence documentation, test-suite databases and
  evaluator, any real LLM run, published-baseline reproduction, literature review, report,
  README for the current pipeline, single entry-point script, `.gitignore`, git repository.

## 3. Invalid or inconsistent results found

| Issue | Evidence | Resolution |
|---|---|---|
| Processed Spider-500 marked `unverified` / `draft` despite human verification | `data/processed/dataset_manifest.json` (old: `{'unverified': 500}`) vs. source file | Source switched to `spider_500.all_human_verified.jsonl`; loader accepts `human_verified`; re-ran `python -m trsql prepare`. Question texts and gold SQL were byte-identical before/after (verified: 0 differences). |
| Config referenced a non-existent source file | `configs/default.yaml` | fixed (one line) |
| `translation_review_500.csv` differs from JSONL for 480 rows | `reports/dataset_audit.md` | CSV is an older export; documented, JSONL is authoritative; nothing overwritten |
| Misspelled SQL keyword (e.g. `SELEC`) classified as `UNSAFE_QUERY` instead of syntax error | new test `tests/test_evaluator.py::test_execution_errors_are_classified` | `trsql/database/executor.py` static check fixed |
| Native gold SQL had no recorded second verifier | `dogrulayan` empty for all 200 rows (at audit time) | **resolved 2026-12-15**: the team named Muhammed Emir Ömür as human reviewer of all 200 items; recorded in `dogrulayan` (workbook) and `reviewer` (JSONL) by `scripts/set_native_reviewer.py`; backups in `backups/2026-12-15_pre_reviewer/`; questions, SQL and author unchanged (cell-by-cell check) |
| 2 English Spider questions contain double spaces | `spider_dev_0009`, `spider_dev_0190` | original Spider text, kept verbatim |

No existing translation was modified. No question was removed or excluded.

## 4. Required fixes / actions (and what was done)

1. Fix dataset source + verification metadata → **done** (see §3).
2. Execute every gold query read-only → **done** for Spider-500 (500/500 SUCCESS);
   **blocked** for Native-200 (no databases) — static `sqlglot` parse instead (200/200 parse).
3. Add evaluator tests → **done** (`tests/test_evaluator.py`, 13 tests).
4. Obtain the official test-suite evaluator and databases → evaluator cloned
   (`third_party/test-suite-sql-eval`, commit e97acc5); databases downloaded from the
   evaluator authors' link to `data/spider/test_suite_database/` (see MONTH1_FINAL_STATUS.md for outcome).
5. Run an open LLM + reproduce a published number → see `results/baseline_reproduction/` and `results/runs/`.
6. Literature review, README, report, entry-point script, `.gitignore` → see MONTH1_FINAL_STATUS.md.
7. **Team action:** add the three native SQLite databases and their source/licence metadata.

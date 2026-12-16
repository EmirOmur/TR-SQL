# MONTH1_FINAL_STATUS — TR-SQL (CMP461, P7), Month 1 (Weeks 1–4)

Authors: **Muhammed Emir Ömür** (Department of Computer Engineering) and **Ecesu Aracı** (Department of Artificial Intelligence and Data Engineering), Hacettepe University, Ankara, Türkiye.
Status as of 2026-12-16. Every number below comes from a saved result file (path given). Status values:
COMPLETE / PARTIALLY COMPLETE / BLOCKED / NOT COMPLETE. Human attestations are listed separately from automated checks.

## Checklist

| # | Requirement | Status | Evidence | Remaining issue |
|---|---|---|---|---|
| 1 | Repository audit | COMPLETE | `MONTH1_AUDIT.md` | — |
| 2a | Spider-500 EN+TR: 500 items, difficulty 115/225/78/82 | COMPLETE | `results/dataset_validation.json` (500 unique ids, distribution matches, UTF-8 valid, 500/500 gold SQL execute) | — |
| 2b | Spider-500 TR human verification | COMPLETE (human attestation) | All 500 Turkish translations human-verified by **Muhammed Emir Ömür**: `reviewer` field in `data/turkish/spider_500.all_human_verified.jsonl` and `data/processed/spider_500.jsonl` (only this field changed; questions and SQL verified identical) | — |
| 2c | Native-200: 200 items, own Turkish schemas, gold SQL validated | COMPLETE (v1.1) | `data/turkish/sorular_v1.1.xlsx` (70/70/60); `results/dataset_validation.json` (200/200 gold execute, 0 empty, 0 parse failures); `results/native_db_fidelity.csv` (181/200 hint results reproduce authoring time) | 19 items depend on republished source data (documented limitation, #2e) |
| 2d | Native-200 authorship and human review | COMPLETE (human attestation) | All 200 questions and original gold SQL **authored by Ecesu Aracı** (`yazan`) and **human-verified by Muhammed Emir Ömür** (`dogrulayan`); drift review: all 19 approved, final approval for tr_017/tr_042/tr_045 on 2026-12-16 with the v1.1 gold SQL retained (`data/turkish/native_drift_review_decisions.json`, `reports/native_drift_review_19_v2.xlsx`, history sheet `surum_gecmisi`) | tr_042 interpretation kept: time-dependent ring service (route 566, 06:00–09:00) not counted — documented limitation |
| 2e | Native databases reconstructed from original open data | COMPLETE | `databases/native/README.md`, `scripts/build_native_dbs.py`, `databases/native/build_manifest.json`; frozen snapshot `archive/native_snapshot_2026-12-15.zip` (release asset; sha256 in `.zip.sha256`; 56 sources with URL/licence/date/SHA-256 in `SOURCES.csv`; offline rebuild verified byte-identical) | Original authoring-time `.sqlite` files unavailable; 19 drift items documented |
| 2f | Native-200 v1.1 (versioned revision) | COMPLETE | `scripts/make_native_v1_1.py`; v1.0 archived in `data/turkish/versions/native_200_v1.0/`; tr_029 'KARAYA'→'KARYA' (same stop, `reports/native_review_checks.md`); metadata-only completion of `yazan` to the full name recorded in `surum_gecmisi` | — |
| 3 | Evaluation harness (EX, EM, per difficulty/DB, valid/invalid, timeouts, latency; tests; no gold leakage) | COMPLETE | `trsql/`; `python -m pytest tests` → 15 passed; leakage guard + test; oracle run on Native-200 EX = 1.0 | — |
| 3b | Official Spider evaluator usable on Windows | COMPLETE | `reports/ts_eval_hang_root_cause.md`; `scripts/ts_eval_safe.py`; identical scores to the unmodified evaluator in 8/8 evaluations (`results/ts_eval_equivalence.json`); 0 unresolved timeouts | — |
| 4 | Literature review ≥10 verified papers, research gap, prior Turkish benchmarks acknowledged | COMPLETE | `literature/related_work.md`, `literature/paper_comparison.csv` (21 papers), `report/references.bib`; TUR2SQL, TURSpider, BIRDTurk acknowledged; no "first Turkish benchmark" claim | — |
| 5 | Published baseline reproduction table | COMPLETE (within tolerance, not exact) | `results/baseline_reproduction/omnisql_qwen25coder7b_q4km_spider_dev_metrics.json`; report baseline table | Q4_K_M quantisation and full-scan value selection differ from the paper |
| 6a | Spider EN 500 and TR 500 runs | COMPLETE | `results/runs/exp1_lang__spider_500__{en,tr}__zero_shot__qwen25_coder_7b__*` (500/500 each) | — |
| 6b | Native-200 run on own schemas, reported separately | COMPLETE | `results/runs/exp3_native__…c839c83713` + `exp3_native_v11_tr029__…`; `results/month1_summary.json` → `native` | — |
| 6c | Gap, paired counts, figure, failure examples, bootstrap, McNemar | COMPLETE | `results/month1_summary.json`, `results/month1_by_difficulty.csv`, `figures/en_tr_gap.pdf`, `results/month1_failure_examples.md` | Failure categories are automatic signals; manual taxonomy is Weeks 5–8 |
| 7 | Reproducibility: README, single entry point, .gitignore, no secrets/weights, licences | COMPLETE | `README.md`, `scripts/run_month1.sh`, `.gitignore`; `LICENSE` (MIT), `DATA_LICENSES.md`, `THIRD_PARTY_NOTICES.md`, `CITATION.cff`, `evaluation/official/{LICENSE,NOTICE.md}` (Apache 2.0); pre-publication scan clean; clean export `scripts/export_public_repo.py` | — |
| 7b | Public GitHub release | COMPLETE | Repository https://github.com/EmirOmur/TR-SQL (public, default branch `main`; built from the clean export `scripts/export_public_repo.py`, local paths redacted); current release https://github.com/EmirOmur/TR-SQL/releases/tag/v1.1.1-month1 (cut from the latest commit) with `native_snapshot_2026-12-15.zip` (SHA-256 `5c97668e1a541599c8fb1179508bd093c9c15d7377acaba5911e338e027ff542`) + `.sha256`; earlier release https://github.com/EmirOmur/TR-SQL/releases/tag/v1.1-month1 kept unchanged (no force-push); commits authored with the GitHub noreply address; both authors approved licences and publication (2026-12-16). Public access verified without authentication (see Publication) | — |
| 8 | Weeks 5–8 plan, risks, named fallback | COMPLETE | Report §8 ("Plan B: small-model, sampled protocol") | — |
| 9 | Report: ACM sigconf, 4 pages main text + references, English, real names | COMPLETE | `report/progress_report.pdf` (pages 1–4 main text, page 5 references; authors Muhammed Emir Ömür, Ecesu Aracı), `report/progress_report.tex`, `report/references.bib`; `report/progress_report_overleaf.zip` (clean build verified, text-identical) | — |
| 9b | Final report consistency audit (2026-12-16) | COMPLETE | `reports/report_number_audit.md` (`scripts/verify_report_numbers.py`: 73 report values recomputed from raw predictions, official evaluator logs, baseline logs and the fidelity CSV — 0 mismatches); figure labels, Table 5 and text agree; 23/23 citations resolve | — |
| 10 | This checklist | COMPLETE | this file | — |

## Results (actual)

Model: Qwen2.5-Coder-7B-Instruct, Ollama `qwen2.5-coder:7b` (GGUF Q4_K_M, digest `dae161e27b0e`), greedy, zero-shot.

| | EX | TS (official) | EM | Valid SQL | Schema err. | Latency (median) |
|---|---|---|---|---|---|---|
| Spider-500 EN | 77.2 | 74.0 | 54.0 | 97.2 | 2.8 | 2.78 s |
| Spider-500 TR | 59.8 | 52.4 | 34.8 | 95.0 | 4.4 | 2.82 s |
| Native-200 v1.1 (own schemas; not a controlled comparison) | 31.5 | – | – | 90.5 | 8.5 | 3.38 s |

* EN–TR gap: absolute **17.4 pp**; relative **22.5 %**; paired bootstrap 95 % CI [13.4, 21.4] (10,000 resamples,
  seed 42); exact McNemar p = 2.0e-16. Paired counts: both correct 282, EN only 104, TR only 17, both wrong 97.
* EX gap by hardness (pp, from exact counts): easy 16.5, medium 17.8, hard 12.8, extra 22.0 (18/82 = 21.95…). Official TS gap: 21.6 pp.
* Native-200: v1.0 as run 32.0 % (tr_029 credited only through two empty results); by DB istanbul_rayli 50.0,
  izmir_ulasim 25.7, izmir_ilce 21.4; subset whose recorded authoring-time hint-query results are reproduced exactly (181) 32.0 %; case-folding items (29) 13.8 %.
* The reviewer-metadata and approval updates of 2026-12-16 changed no prediction or score
  (`results/month1_summary.json` recomputed and compared: identical).

| Paper | Model | Split | Published | Reproduced | Abs. dev. | Rel. dev. |
|---|---|---|---|---|---|---|
| OmniSQL (Li et al. 2025), Table 4 | Qwen2.5-Coder-7B-Instruct | Spider dev (1,034), TS | 73.4 | 72.2 | 1.2 | 1.6 % |

## Licensing (approved by both authors, 2026-12-16)

| Component | Licence |
|---|---|
| Original source code | MIT, © 2026 Muhammed Emir Ömür and Ecesu Aracı |
| Spider-500 (translations + Spider questions/SQL) | CC BY-SA 4.0 (Spider is CC BY-SA 4.0) |
| Native-200 questions and gold SQL | CC BY 4.0 |
| Native DB snapshot and source files (release asset) | original licences: İzmir BB Açık Veri Lisansı (CC BY 4.0), İBB Açık Veri Lisansı v1.0; attribution in archive README |
| `evaluation/official/` (Spider evaluator) | Apache 2.0, licence + notice kept |
| test-suite-sql-eval, OmniSQL, Spider DBs, model weights | not redistributed |

Redistribution check: OmniSQL's code repository states **no licence**, so no OmniSQL text is redistributed — the
baseline script now reads the prompt template from the user's own checkout (hash-checked; regenerated prompts are
byte-identical to the saved ones, 1,034/1,034), and the saved prompt files are excluded from the public repository.

## Final audit corrections (2026-12-16; no data, gold SQL, prediction or review decision changed)

* Double rounding fixed: per-hardness values were rounded to 2 decimals in the summary and then to 1 in the report.
  Now every report value is rounded once from exact counts (new count fields in `results/month1_summary.json`; all
  existing fields unchanged). Effects: extra-hard EX gap 21.9 → **22.0** (now equal to Figure 2); bootstrap CI bounds
  easy [8.7, 24.4] → [8.7, 24.3] and hard [3.9, 23.1] → [3.8, 23.1]. No other number changed.
* 181-item statement made precise: their *recorded authoring-time hint-query results are reproduced exactly* (not
  "database content identical").
* "500/700 unique ids" → unique ids for all 700 items (500 Spider, 200 native).
* Case-folding plan: SQLite `LIKE` ignores collations and folds ASCII only, so the engine-side control combines a Turkish
  collation (`=`, `ORDER BY`) with a Turkish-folding `like()` override.
* Subtitle: "Interim Report, Month 1: Turkish Text-to-SQL Benchmark"; Ecesu Aracı's affiliation: Department of Artificial
  Intelligence and Data Engineering, Hacettepe University, Ankara, Türkiye.

## Integrity notes

* No result was fabricated; failed predictions count as wrong over the full denominators (200 / 500 / 1,034).
* No gold SQL in prompts. No verified translation, question or gold SQL was changed by the metadata updates.
* The only content revision is the documented, reviewer-approved v1.1 change of tr_029; v1.0 and v1.1 numbers are both reported.
* No LLM inference was repeated for the evaluator fix or the release preparation.

## Publication (2026-12-16)

* Repository: https://github.com/EmirOmur/TR-SQL
* Current release: https://github.com/EmirOmur/TR-SQL/releases/tag/v1.1.1-month1 — cut from the latest commit; assets `native_snapshot_2026-12-15.zip`
  (SHA-256 `5c97668e1a541599c8fb1179508bd093c9c15d7377acaba5911e338e027ff542`) and its `.sha256`. Linked from the report (Reproducibility), `README.md` and the release notes;
  `CITATION.cff` version 1.1.1 with `repository-code`.
* Earlier release: https://github.com/EmirOmur/TR-SQL/releases/tag/v1.1-month1 — tag kept unchanged (points to the first commit). Its asset was replaced once on publication
  day because the first checksum file had Windows line endings (`sha256sum -c` failed on Linux; the ZIP matched its hash);
  it now carries the same asset as v1.1.1-month1.
* Verification method: anonymous HTTP requests (repository, release pages, raw files) and anonymous download of the
  release assets followed by `sha256sum -c`, `SHA256SUMS` check and offline database rebuild (byte-identical).

## Manual actions for the team

1. Upload `report/progress_report_overleaf.zip` to Overleaf (compiler: XeLaTeX) if the course requires Overleaf.

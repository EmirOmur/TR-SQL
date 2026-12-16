# Official test-suite evaluator hangs on Windows: root cause and fix (2026-12-16)

## Symptom
`third_party/test-suite-sql-eval/evaluation.py --etype exec` intermittently stalled with **no CPU
progress** (e.g. 54 s CPU frozen for > 5 min) on `pred_en_omnisql_prompt.sql`, `pred_en.sql` and
`pred_tr.sql`. The same inputs finished normally on other attempts (1–4 min). Ollama inference just
after the baseline evaluation failed with `WinError 10048` (local address already in use).

## Diagnosis
1. **Not a slow SQL query.** The evaluator was re-run with an enforced 60 s per-query limit
   (`scripts/ts_eval_safe.py`) on the file that hung: 27,502 executions, **0 queries exceeded 60 s**,
   finished in 3.6 min (`results/ts_eval_spider500/diag_TS_en_omnisql.log`, `diag_timeouts.csv` empty).
2. **The official per-query timeout is ineffective.** `exec_eval.exec_on_db` wraps
   `asyncio.wait_for(exec_on_db_(...), 60)` around a coroutine that calls `sqlite3` synchronously and
   never awaits, so the timeout can never fire. (Latent; no query triggered it here.)
3. **Root cause of the hang: local port exhaustion caused by `asyncio.run`.** `eval_exec_match` calls
   `asyncio.run()` twice per database per item (~27,500 calls for one Spider-500 test-suite evaluation,
   ~57,000 for the 1,034-question baseline). On Windows each `asyncio.run` creates a `ProactorEventLoop`,
   which opens a loopback TCP socket pair. Measured on this machine: 3,000 `asyncio.run` calls added
   ~1,550 sockets in `TIME_WAIT` (12,957 → 14,509); the dynamic port range is 16,384 ports
   (`netsh int ipv4 show dynamicport tcp`) and `TIME_WAIT` lasts ~2 min. Consecutive evaluations
   therefore exhaust the port range; creating the next socket pair then blocks and the evaluator
   idles. This also explains the Ollama `WinError 10048`.

## Fix (`scripts/ts_eval_safe.py`; the official code is not modified)
* `exec_eval`'s `asyncio` name is replaced by a shim whose `run()` completes the never-awaiting
  coroutine synchronously (`coro.send(None)`): same return value, no event loop, no sockets.
* `exec_eval.exec_on_db` is replaced by an equivalent executor (official `replace_cur_year`,
  `get_cursor_from_path`, same error handling) that **enforces** the official 60 s limit via
  `sqlite3`'s progress handler and returns the official `('exception', TimeoutError)` on timeout.
* **Checkpointing:** each (database file, query) result is stored in
  `results/ts_eval_exec_cache.sqlite` and committed immediately; interrupted or repeated evaluations
  reuse completed executions. `run_ts_eval` (scripts/reproduce_omnisql_baseline.py) additionally reuses a
  saved evaluator log when its inputs are unchanged.
* **Timeouts are reported separately** in `<log>.timeouts.csv` (item index, database, seconds, query).
* Parsing, value plugging, DISTINCT handling, bag/order comparison and scoring are the unmodified
  official code (`runpy` of `evaluation.py` with the official arguments).

## Equivalence with the official evaluator (`scripts/check_ts_eval_equivalence.py`)
Every evaluation the unmodified official evaluator had completed was re-scored from the saved
prediction files (no LLM inference). Scores (easy / medium / hard / extra / all) are **identical in all
8 cases**; 0 timeouts (`results/ts_eval_equivalence.json`):

| case | official = safe |
|---|---|
| Spider-500 EX, EN | 0.913 / 0.871 / 0.744 / 0.573 / 0.812 |
| Spider-500 TS, EN | 0.904 / 0.782 / 0.667 / 0.463 / 0.740 |
| Spider-500 EX, TR | 0.730 / 0.644 / 0.603 / 0.366 / 0.612 |
| Spider-500 TS, TR | 0.713 / 0.533 / 0.538 / 0.220 / 0.524 |
| Spider-500 EX, EN, OmniSQL prompt | 0.922 / 0.876 / 0.667 / 0.549 / 0.800 |
| Spider-500 TS, EN, OmniSQL prompt | 0.913 / 0.773 / 0.577 / 0.402 / 0.714 |
| Baseline, Spider dev 1,034, EX | 0.931 / 0.861 / 0.695 / 0.530 / 0.797 |
| Baseline, Spider dev 1,034, TS | 0.919 / 0.774 / 0.621 / 0.398 / 0.722 |

## Unresolved timeouts
None. No prediction or gold query exceeded the official 60 s limit in any evaluation.

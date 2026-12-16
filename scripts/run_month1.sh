#!/usr/bin/env bash
# Single entry point that reproduces every Month-1 result from scratch.
# Requires: the `p7-trsql` environment (or `pip install -r requirements.txt`), Spider 1.0 under
# data/spider/, Ollama running with `qwen2.5-coder:7b` pulled, and (optional, for TS) the Spider
# test-suite databases under data/spider/test_suite_database/.
#   bash scripts/run_month1.sh            # everything
#   STEP=validate bash scripts/run_month1.sh   # a single step
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-python}
export PYTHONIOENCODING=utf-8
STEP=${STEP:-all}

run() { [[ "$STEP" == all || "$STEP" == "$1" ]]; }

if run tests; then
  $PY -m pytest -q tests
fi
if run prepare; then
  $PY -m trsql prepare                       # data/processed/*, reports/dataset_audit.md
  $PY -m trsql semantics                     # reports/turkish_sql_semantics.md
fi
if run nativedb; then
  # Native databases: rebuilt from the original open datasets (databases/native/README.md).
  # Uses the archived snapshot if present; otherwise downloads a fresh one (may drift, see README).
  # Exact experiment databases: rebuilt offline from the frozen, checksummed archive (never re-downloaded).
  SNAP=${NATIVE_SNAPSHOT:-2026-12-15}
  ARC=archive/native_snapshot_$SNAP
  [[ -d $ARC ]] || { [[ -f $ARC.zip ]] && (cd archive && unzip -q native_snapshot_$SNAP.zip); }
  if [[ -d $ARC ]]; then
    $PY $ARC/scripts/verify_snapshot.py      # checksums + byte-identical offline rebuild
    SRC=$ARC/sources
  else
    echo "WARNING: no archive for $SNAP; downloading current sources (results will drift, see databases/native/README.md)"
    [[ -d data/raw/native_sources/$SNAP ]] || $PY scripts/fetch_native_sources.py --snapshot "$SNAP"
    SRC=data/raw/native_sources/$SNAP
  fi
  $PY scripts/build_native_dbs.py --snapshot "$SNAP" --src "$SRC" --out databases/native_build
  $PY scripts/check_native_fidelity.py --db-dir databases/native_build --out results/native_db_fidelity.csv
  for d in izmir_ulasim izmir_ilce istanbul_rayli; do
    mkdir -p databases/native/$d && cp databases/native_build/$d/$d.sqlite databases/native/$d/
  done
  cp databases/native_build/build_manifest.json databases/native/
fi
if run validate; then
  $PY -m trsql validate                      # reports/dataset_validation.*, gold_sql_failures.csv
  $PY scripts/validate_month1.py             # results/dataset_validation.json, *_statistics.csv, gold_sql_validation.csv
fi
if run baseline; then
  # Published baseline: OmniSQL (PVLDB 2025) Table 4, Qwen2.5-Coder-7B-Instruct, Spider dev, greedy.
  $PY scripts/reproduce_omnisql_baseline.py --split dev
fi
if run experiments; then
  # Paired EN vs TR on Spider-500 (only the question language changes), zero-shot.
  $PY -m trsql evaluate --config configs/experiments/spider_language_comparison.yaml --model qwen25_coder_7b --resume
  # Native-200 on its own Turkish schemas (databases/native/<db>/<db>.sqlite; built by STEP=nativedb).
  $PY -m trsql evaluate --config configs/experiments/native.yaml --model qwen25_coder_7b --resume
  # Native-200 v1.1: items revised after review are re-inferred individually (here: tr_029)
  $PY -m trsql evaluate --config configs/experiments/native.yaml --model qwen25_coder_7b --ids tr_029 \
      --name exp3_native_v11_tr029 --resume
fi
if run review; then
  # Native-200 drift review support (read-only): verification queries + review workbook
  $PY scripts/native_review_checks.py         # reports/native_review_checks.md
  $PY scripts/make_drift_review.py            # reports/native_drift_review_19_v2.xlsx
fi
if run analyze; then
  # Official Spider evaluator runs through scripts/ts_eval_safe.py (reports/ts_eval_hang_root_cause.md)
  $PY scripts/analyze_month1.py               # results/month1_*.{json,csv,md}, figures/en_tr_gap.*
fi
if run report; then
  $PY scripts/make_report_macros.py            # report/results_macros.tex (numbers only from saved results)
  # TeX: tectonic 0.17 (on Windows we use an isolated conda env: conda create -n texenv -c conda-forge tectonic)
  TECTONIC=${TECTONIC:-tectonic}
  (cd report && $TECTONIC progress_report.tex)  # report/progress_report.pdf (4 pages of main text + references)
  $PY scripts/package_overleaf.py              # report/progress_report_overleaf.zip
fi

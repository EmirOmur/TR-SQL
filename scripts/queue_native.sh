#!/usr/bin/env bash
# Queued Native-200 experiment. Does NOT interrupt running experiments:
#  1. waits until no other TR-SQL inference job (trsql evaluate / reproduce_omnisql_baseline) is running;
#  2. waits until all three native SQLite databases exist under databases/native/<db>/<db>.sqlite;
#  3. re-validates native gold SQL by executing it read-only, then runs the native evaluation with the
#     same model/prompt/decoding as the Spider runs. Native questions are evaluated ONLY against their
#     own Turkish schemas (trsql.datasets.registry: native_200 -> paths.native_db_dir).
# Gives up after MAX_WAIT_H hours (default 72) and logs why.
set -uo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-python}
export PYTHONIOENCODING=utf-8
LOG=results/logs/native_queue.log
MAX_WAIT_H=${MAX_WAIT_H:-72}
DBS=(izmir_ulasim izmir_ilce istanbul_rayli)
mkdir -p results/logs
log() { echo "[$(date '+%F %T')] $*" | tee -a "$LOG"; }
start=$(date +%s)
log "native queue started (waiting for GPU jobs to finish and for native databases)"
while true; do
  others=$(powershell -NoProfile -ExecutionPolicy Bypass -File scripts/count_inference_jobs.ps1 2>/dev/null | tr -cd '0-9')
  missing=()
  for d in "${DBS[@]}"; do [ -f "databases/native/$d/$d.sqlite" ] || missing+=("$d"); done
  if [ "${others:-0}" = "0" ] && [ ${#missing[@]} -eq 0 ]; then break; fi
  if [ $(( $(date +%s) - start )) -gt $(( MAX_WAIT_H * 3600 )) ]; then
    log "GAVE UP after ${MAX_WAIT_H}h: other_jobs=${others:-?} missing_dbs=${missing[*]:-none}"
    exit 2
  fi
  sleep 300
done
log "starting: native databases present, no other inference job running"
$PY -m trsql validate --dataset native_200 >> "$LOG" 2>&1
$PY scripts/validate_month1.py >> "$LOG" 2>&1
$PY -m trsql evaluate --config configs/experiments/native.yaml --model qwen25_coder_7b --resume >> "$LOG" 2>&1
log "native evaluation finished with exit code $?"

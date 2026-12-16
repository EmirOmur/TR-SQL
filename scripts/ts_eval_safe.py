"""Run the official Spider test-suite evaluator (third_party/test-suite-sql-eval/evaluation.py) with an
*enforced* per-query timeout and per-query checkpointing. Command-line arguments are identical to the
official evaluation.py, and so is the printed output.

Root causes this fixes (diagnosed 2026-12-16):
1. Windows: eval_exec_match calls asyncio.run() twice per database per item (~27,500 times for one
   Spider-500 test-suite evaluation). Every asyncio.run creates a ProactorEventLoop, which opens a loopback
   TCP socket pair; measured: 3,000 calls leave ~1,550 sockets in TIME_WAIT (120 s). With the default
   dynamic port range of 16,384 ports, the evaluator exhausts local ports and then stalls with no CPU use
   (the observed hangs; the same exhaustion made Ollama fail with WinError 10048 after the baseline run).
   Fix: exec_eval's `asyncio` is replaced by a shim whose run() completes the (never-awaiting) coroutine
   synchronously: identical results, no event loop, no sockets.
2. exec_eval.exec_on_db wraps the synchronous sqlite3 call `exec_on_db_` in
asyncio.wait_for(..., TIMEOUT=60). The coroutine never awaits, so the timeout can never fire: one
runaway prediction (e.g. a cross join on a large test-suite database) blocks the whole evaluation.

What is changed (only the query executor; the official code is not modified on disk):
  * exec_eval.exec_on_db is replaced by an equivalent that applies replace_cur_year, opens the database
    through the official get_cursor_from_path (same text_factory), and aborts the query after the official
    TIMEOUT (60 s, overridable with --query-timeout) via sqlite3's progress handler. A timed-out query
    returns ('exception', TimeoutError), exactly what the official code intends: the prediction is wrong;
    a gold timeout triggers the official assertion.
  * Every (database file, query) result is stored in a checkpoint cache (SQLite, --cache), so an interrupted
    or repeated run reuses completed executions. Cache entries store the official (flag, denotation) pair.
  * Every timeout is appended to --timeouts (CSV: item index, database, role, seconds, query) so unresolved
    timeouts are reported separately.
Everything else (parsing, value plugging, DISTINCT handling, bag/order comparison, scoring, output) is the
unmodified official code.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import pickle
import runpy
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TS = ROOT / "third_party" / "test-suite-sql-eval"


class _SyncAsyncio:
    """Stand-in for the `asyncio` name inside exec_eval. The official coroutines never await, so running them
    to completion with coro.send(None) gives exactly the same return value as asyncio.run, without creating
    an event loop (on Windows every ProactorEventLoop opens a loopback socket pair)."""

    @staticmethod
    def run(coro):
        try:
            coro.send(None)
        except StopIteration as stop:
            return stop.value
        coro.close()
        raise RuntimeError("coroutine awaited: cannot run synchronously")

    def __getattr__(self, name):
        import asyncio
        return getattr(asyncio, name)


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--timeouts", required=True)
    ap.add_argument("--query-timeout", type=float, default=None)
    own, rest = ap.parse_known_args()
    own.cache, own.timeouts = str(Path(own.cache).resolve()), str(Path(own.timeouts).resolve())

    sys.path.insert(0, str(TS))
    os.chdir(TS)
    import exec_eval  # official module

    limit = own.query_timeout or exec_eval.TIMEOUT
    cache = sqlite3.connect(own.cache)
    cache.execute("CREATE TABLE IF NOT EXISTS r (k TEXT PRIMARY KEY, v BLOB)")
    tpath = Path(own.timeouts)
    new_file = not tpath.exists()
    tlog = open(tpath, "a", newline="", encoding="utf-8")
    tw = csv.writer(tlog)
    if new_file:
        tw.writerow(["item_index", "database", "seconds", "cached", "query"])
    state = {"item": -1, "hits": 0, "miss": 0}

    def run_query(sqlite_path: str, query: str):
        query = exec_eval.replace_cur_year(query)
        cursor = exec_eval.get_cursor_from_path(sqlite_path)
        con = cursor.connection
        deadline = time.monotonic() + limit
        con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        t0 = time.monotonic()
        try:
            cursor.execute(query)
            result = cursor.fetchall()
            return "result", result
        except sqlite3.OperationalError as e:
            if time.monotonic() >= deadline and "interrupt" in str(e).lower():
                tw.writerow([state["item"], sqlite_path, round(time.monotonic() - t0, 1), False, query])
                tlog.flush()
                return "exception", TimeoutError
            return "exception", e
        except Exception as e:  # noqa: BLE001  (official: any exception -> 'exception')
            return "exception", e
        finally:
            cursor.close()
            con.close()

    async def exec_on_db(sqlite_path: str, query: str, process_id: str = "", timeout: int = limit):
        key = hashlib.sha256(f"{os.path.abspath(sqlite_path)}\0{query}\0{limit}".encode("utf-8")).hexdigest()
        row = cache.execute("SELECT v FROM r WHERE k = ?", (key,)).fetchone()
        if row is not None:
            state["hits"] += 1
            flag, payload = pickle.loads(row[0])
            if flag == "exception" and payload == "TimeoutError":
                tw.writerow([state["item"], sqlite_path, "", True, query])
                return "exception", TimeoutError
            return (flag, payload) if flag == "result" else ("exception", Exception(payload))
        state["miss"] += 1
        flag, payload = run_query(sqlite_path, query)
        stored = payload if flag == "result" else ("TimeoutError" if payload is TimeoutError else repr(payload))
        cache.execute("INSERT OR REPLACE INTO r VALUES (?, ?)", (key, pickle.dumps((flag, stored))))
        cache.commit()  # checkpoint after every execution
        return flag, payload

    official_match = exec_eval.eval_exec_match

    def eval_exec_match(*args, **kwargs):
        state["item"] += 1
        return official_match(*args, **kwargs)

    exec_eval.exec_on_db = exec_on_db
    exec_eval.asyncio = _SyncAsyncio()  # no event loop per query (see module docstring, root cause 2)
    exec_eval.eval_exec_match = eval_exec_match
    sys.argv = [str(TS / "evaluation.py")] + rest
    try:
        runpy.run_path(str(TS / "evaluation.py"), run_name="__main__")
    finally:
        tlog.close()
        print(f"[ts_eval_safe] query timeout {limit}s; cache hits {state['hits']}, executions {state['miss']}",
              file=sys.stderr)


if __name__ == "__main__":
    main()

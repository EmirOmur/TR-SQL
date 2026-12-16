"""Safe execution of untrusted SQL against SQLite.

Layered protections:
1. Static check: a single statement whose leading keyword is SELECT / WITH / VALUES.
2. Read-only URI connection (`mode=ro`) + `PRAGMA query_only=ON`.
3. Extension loading disabled.
4. SQLite authorizer: only SELECT / READ / FUNCTION / RECURSIVE actions are permitted
   (blocks ATTACH, PRAGMA, writes, DDL, transactions); `load_extension` and similar functions denied.
5. Wall-clock timeout enforced by a progress handler (query interrupted, not truncated).
6. Result-size limit: if more than `max_rows` rows are produced the result is reported as
   RESULT_LIMIT_EXCEEDED and no rows are returned (results are never silently truncated).
7. Optional `isolation="process"`: execution in a separate worker process that is killed on a
   hard timeout (protects against hangs inside SQLite C code).
"""
from __future__ import annotations

import multiprocessing as mp
import re
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

SUCCESS = "SUCCESS"
SQL_EXTRACTION_ERROR = "SQL_EXTRACTION_ERROR"
SQL_SYNTAX_ERROR = "SQL_SYNTAX_ERROR"
UNKNOWN_TABLE = "UNKNOWN_TABLE"
UNKNOWN_COLUMN = "UNKNOWN_COLUMN"
AMBIGUOUS_COLUMN = "AMBIGUOUS_COLUMN"
UNSUPPORTED_FUNCTION = "UNSUPPORTED_FUNCTION"
TIMEOUT = "TIMEOUT"
UNSAFE_QUERY = "UNSAFE_QUERY"
RESULT_LIMIT_EXCEEDED = "RESULT_LIMIT_EXCEEDED"
DATABASE_ERROR = "DATABASE_ERROR"
DATABASE_MISSING = "DATABASE_MISSING"
MODEL_ERROR = "MODEL_ERROR"

SCHEMA_ERRORS = {UNKNOWN_TABLE, UNKNOWN_COLUMN, AMBIGUOUS_COLUMN}

_ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
if hasattr(sqlite3, "SQLITE_RECURSIVE"):
    _ALLOWED_ACTIONS.add(sqlite3.SQLITE_RECURSIVE)
_DENIED_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "sqlite_offset"}

_SQL_STATEMENT_KEYWORDS = {"ALTER", "ANALYZE", "ATTACH", "BEGIN", "COMMIT", "CREATE", "DELETE", "DETACH", "DROP",
                           "END", "EXPLAIN", "INSERT", "PRAGMA", "REINDEX", "RELEASE", "REPLACE", "ROLLBACK",
                           "SAVEPOINT", "UPDATE", "UPSERT", "VACUUM"}
_LEADING = re.compile(r"^\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*[\(\s]*([A-Za-z]+)", re.S)


@dataclass
class ExecutionResult:
    status: str
    rows: list = field(default_factory=list)
    columns: list = field(default_factory=list)
    row_count: int = 0
    execution_time_ms: float = 0.0
    error_type: str | None = None
    error_message: str | None = None
    warnings: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == SUCCESS

    def to_dict(self, include_rows: bool = False) -> dict:
        d = asdict(self)
        if not include_rows:
            d.pop("rows")
        return d


def strip_sql(sql: str) -> str:
    sql = (sql or "").strip()
    while sql.endswith(";"):
        sql = sql[:-1].rstrip()
    return sql


def static_check(sql: str) -> tuple[str, str] | None:
    """Return (status, message) when the statement is rejected before execution."""
    if not sql:
        return SQL_EXTRACTION_ERROR, "empty SQL"
    m = _LEADING.match(sql)
    kw = m.group(1).upper() if m else ""
    if kw not in ("SELECT", "WITH", "VALUES"):
        if kw not in _SQL_STATEMENT_KEYWORDS:  # e.g. a misspelled "SELEC": not a statement at all
            return SQL_SYNTAX_ERROR, f"unknown leading keyword {kw or '?'}"
        return UNSAFE_QUERY, f"statement type {kw or '?'} is not allowed (read-only SELECT/WITH only)"
    if not sqlite3.complete_statement(sql + ";"):
        return SQL_SYNTAX_ERROR, "incomplete SQL statement"
    return None


def classify_error(exc: BaseException) -> str:
    msg = str(exc).lower()
    if "interrupted" in msg:
        return TIMEOUT
    if "not authorized" in msg or "prohibited" in msg or "readonly" in msg or "read-only" in msg:
        return UNSAFE_QUERY
    if "one statement at a time" in msg:
        return UNSAFE_QUERY
    if "no such table" in msg:
        return UNKNOWN_TABLE
    if "no such column" in msg:
        return UNKNOWN_COLUMN
    if "ambiguous column" in msg:
        return AMBIGUOUS_COLUMN
    if "no such function" in msg or "wrong number of arguments" in msg:
        return UNSUPPORTED_FUNCTION
    if "syntax error" in msg or "incomplete input" in msg or "unrecognized token" in msg:
        return SQL_SYNTAX_ERROR
    return DATABASE_ERROR


def _authorizer(action, arg1, arg2, dbname, source):
    if action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_DENY if (arg2 or "").lower() in _DENIED_FUNCTIONS else sqlite3.SQLITE_OK
    if action in _ALLOWED_ACTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _execute_inprocess(db_path: str, sql: str, timeout_s: float, max_rows: int,
                       register_functions=None) -> ExecutionResult:
    sql = strip_sql(sql)
    rejected = static_check(sql)
    if rejected:
        return ExecutionResult(status=rejected[0], error_type=rejected[0], error_message=rejected[1])
    p = Path(db_path)
    if not p.is_file():
        return ExecutionResult(status=DATABASE_MISSING, error_type=DATABASE_MISSING,
                               error_message=f"database not found: {p.name}")
    warnings: list[str] = []

    def text_factory(b: bytes):
        try:
            return b.decode("utf-8")
        except UnicodeDecodeError:
            if "invalid_utf8_in_result" not in warnings:
                warnings.append("invalid_utf8_in_result")
            return b.decode("utf-8", errors="backslashreplace")

    start = time.perf_counter()
    try:
        con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)
    except sqlite3.Error as e:
        return ExecutionResult(status=DATABASE_ERROR, error_type=DATABASE_ERROR, error_message=str(e))
    try:
        if hasattr(con, "enable_load_extension"):
            con.enable_load_extension(False)
        con.text_factory = text_factory
        con.execute("PRAGMA query_only = ON")
        if register_functions:
            register_functions(con)
        con.set_authorizer(_authorizer)
        deadline = time.perf_counter() + timeout_s
        con.set_progress_handler(lambda: 1 if time.perf_counter() > deadline else 0, 1000)
        try:
            cur = con.execute(sql)
            columns = [d[0] for d in (cur.description or [])]
            rows = []
            while True:
                chunk = cur.fetchmany(1000)
                if not chunk:
                    break
                rows.extend(chunk)
                if len(rows) > max_rows:
                    elapsed = (time.perf_counter() - start) * 1000
                    return ExecutionResult(status=RESULT_LIMIT_EXCEEDED, columns=columns, row_count=len(rows),
                                           execution_time_ms=round(elapsed, 3), error_type=RESULT_LIMIT_EXCEEDED,
                                           error_message=f"more than {max_rows} rows", warnings=warnings)
        except (sqlite3.Error, sqlite3.Warning) as e:
            elapsed = (time.perf_counter() - start) * 1000
            status = classify_error(e)
            return ExecutionResult(status=status, execution_time_ms=round(elapsed, 3), error_type=status,
                                   error_message=str(e), warnings=warnings)
        except (OverflowError, MemoryError, ValueError) as e:
            status = DATABASE_ERROR
            return ExecutionResult(status=status, error_type=status, error_message=f"{type(e).__name__}: {e}")
        elapsed = (time.perf_counter() - start) * 1000
        return ExecutionResult(status=SUCCESS, rows=[tuple(r) for r in rows], columns=columns,
                               row_count=len(rows), execution_time_ms=round(elapsed, 3), warnings=warnings)
    finally:
        con.close()


def _worker_loop(conn):
    while True:
        msg = conn.recv()
        if msg is None:
            break
        db_path, sql, timeout_s, max_rows = msg
        conn.send(_execute_inprocess(db_path, sql, timeout_s, max_rows))


class SafeExecutor:
    def __init__(self, timeout_s: float = 10.0, max_rows: int = 100_000, isolation: str = "inprocess",
                 register_functions=None):
        if isolation not in ("inprocess", "process"):
            raise ValueError("isolation must be 'inprocess' or 'process'")
        if isolation == "process" and register_functions is not None:
            raise ValueError("custom functions are only supported with isolation='inprocess'")
        self.timeout_s = timeout_s
        self.max_rows = max_rows
        self.isolation = isolation
        self.register_functions = register_functions
        self._proc = None
        self._conn = None

    def config(self) -> dict:
        return {"timeout_s": self.timeout_s, "max_rows": self.max_rows, "isolation": self.isolation,
                "custom_functions": bool(self.register_functions)}

    def execute(self, db_path: Path | str, sql: str) -> ExecutionResult:
        if self.isolation == "inprocess":
            return _execute_inprocess(str(db_path), sql, self.timeout_s, self.max_rows, self.register_functions)
        return self._execute_process(str(db_path), sql)

    # ---- process isolation -------------------------------------------------
    def _ensure_worker(self):
        if self._proc is None or not self._proc.is_alive():
            ctx = mp.get_context("spawn")
            parent, child = ctx.Pipe()
            self._proc = ctx.Process(target=_worker_loop, args=(child,), daemon=True)
            self._proc.start()
            self._conn = parent

    def _execute_process(self, db_path: str, sql: str) -> ExecutionResult:
        self._ensure_worker()
        start = time.perf_counter()
        self._conn.send((db_path, sql, self.timeout_s, self.max_rows))
        hard_limit = self.timeout_s + 5.0
        if self._conn.poll(hard_limit):
            try:
                return self._conn.recv()
            except EOFError:
                pass
        self.close(kill=True)
        return ExecutionResult(status=TIMEOUT, execution_time_ms=round((time.perf_counter() - start) * 1000, 3),
                               error_type=TIMEOUT, error_message=f"worker killed after {hard_limit:.1f}s")

    def close(self, kill: bool = False):
        if self._proc is not None:
            try:
                if not kill and self._proc.is_alive():
                    self._conn.send(None)
                    self._proc.join(2)
            except Exception:  # noqa: BLE001
                pass
            if self._proc.is_alive():
                self._proc.kill()
                self._proc.join(2)
        self._proc = None
        self._conn = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

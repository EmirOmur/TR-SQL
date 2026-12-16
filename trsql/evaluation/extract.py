"""Deterministic SQL extraction from raw model output.

Only formatting cleanup is performed (reasoning blocks, markdown fences, 'SQL:' prefixes,
trailing prose, trailing semicolons). Joins, predicates, identifiers and aggregations are never
changed. If several statements are present, the first one is kept and a flag is recorded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\n?(.*?)```", re.S)
_CTE = r"WITH\s+(?:RECURSIVE\s+)?[\w\"`\[\]]+\s*(?:\([^)]*\))?\s+AS\s*\("
_START = re.compile(r"(?im)^\s*(?:sql\s*:\s*)?((?:" + _CTE + r"|SELECT\b))")
_START_ANY = re.compile(r"(?i)\b(" + _CTE + r"|SELECT\b)")
_OTHER_STMT = re.compile(r"(?i)^\s*(INSERT|UPDATE|DELETE|DROP|ATTACH|DETACH|CREATE|ALTER|PRAGMA|REPLACE|VACUUM|"
                         r"REINDEX|ANALYZE|BEGIN|COMMIT)\b")


@dataclass
class Extraction:
    sql: str | None
    status: str                    # ok | empty_output | no_sql_found
    flags: list = field(default_factory=list)


def _split_first_statement(text: str) -> tuple[str, bool]:
    """Cut at the first semicolon outside quotes. Returns (statement, had_more_content)."""
    q = None
    for i, ch in enumerate(text):
        if q:
            if ch == q:
                q = None
        elif ch in ("'", '"', "`"):
            q = ch
        elif ch == ";":
            rest = text[i + 1:].strip()
            return text[:i], bool(rest)
    return text, False


def _cut_trailing_prose(sql: str) -> tuple[str, bool]:
    """Drop text after a blank line when it does not look like SQL continuation."""
    parts = re.split(r"\n\s*\n", sql, maxsplit=1)
    if len(parts) == 2 and not re.match(r"(?i)\s*(SELECT|FROM|WHERE|GROUP|ORDER|HAVING|LIMIT|UNION|INTERSECT|"
                                        r"EXCEPT|JOIN|AND|OR|ON|\(|\))", parts[1]):
        return parts[0], True
    return sql, False


def extract_sql(raw: str | None) -> Extraction:
    if raw is None or not raw.strip():
        return Extraction(None, "empty_output")
    flags = []
    text = raw
    if _THINK.search(text):
        text = _THINK.sub("", text)
        flags.append("removed_think_block")
    elif "</think>" in text.lower():  # unterminated opening tag stripped by the server
        text = text[text.lower().rfind("</think>") + len("</think>"):]
        flags.append("removed_think_prefix")
    fences = _FENCE.findall(text)
    candidate = None
    if fences:
        sql_fences = [b for lang, b in fences if lang.lower() in ("sql", "sqlite", "")]
        blocks = sql_fences or [b for _, b in fences]
        for b in blocks:
            if _START_ANY.search(b):
                candidate = b
                break
        if candidate is None and blocks and blocks[0].strip():
            candidate = blocks[0]  # non-SELECT statement inside a fence: surfaced, executor decides
        if candidate is not None:
            flags.append("markdown_fence")
            if len(blocks) > 1:
                flags.append("multiple_code_blocks")
    if candidate is None:
        m = _START.search(text) or _START_ANY.search(text)
        if not m:
            m2 = _OTHER_STMT.match(text)
            if m2:  # e.g. DROP/DELETE/ATTACH: surfaced so the executor can label it UNSAFE_QUERY
                stmt, more = _split_first_statement(text.strip())
                return Extraction(stmt.strip(), "ok", flags + ["non_select_statement"]
                                  + (["multiple_statements_first_kept"] if more else []))
            return Extraction(None, "no_sql_found", flags)
        candidate = text[m.start(1):]
        if m.start(1) > 0 and text[:m.start(1)].strip():
            flags.append("leading_text_removed")
        candidate, cut = _cut_trailing_prose(candidate)
        if cut:
            flags.append("trailing_text_removed")
    candidate = candidate.strip()
    stmt, more = _split_first_statement(candidate)
    if more:
        flags.append("multiple_statements_first_kept")
    sql = stmt.strip()
    if not sql:
        return Extraction(None, "no_sql_found", flags)
    return Extraction(sql, "ok", flags)

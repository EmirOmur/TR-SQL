"""Deterministic SQLite schema extraction and rendering (DDL / compact / sample values / aliases)."""
from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from trsql.database.normalization import build_alias_map

_SIMPLE_IDENT = re.compile(r"^[^\W\d]\w*$", re.UNICODE)
_SQL_KEYWORDS = {
    "select", "from", "where", "group", "order", "by", "limit", "table", "index", "join", "on", "as",
    "and", "or", "not", "in", "is", "null", "values", "insert", "update", "delete", "create", "drop",
    "union", "except", "intersect", "having", "case", "when", "then", "else", "end", "default", "check",
    "primary", "foreign", "key", "references", "unique", "all", "distinct", "like", "between", "exists",
    "to", "into", "set", "with", "desc", "asc", "transaction", "match", "release", "row", "rows",
}


def quote_ident(name: str) -> str:
    if _SIMPLE_IDENT.match(name) and name.lower() not in _SQL_KEYWORDS:
        return name
    return '"' + name.replace('"', '""') + '"'


@dataclass
class Column:
    name: str
    type: str
    notnull: bool
    pk: int  # position in primary key (0 = not part of PK)


@dataclass
class ForeignKey:
    from_columns: list[str]
    ref_table: str
    to_columns: list[str]


@dataclass
class Table:
    name: str
    columns: list[Column]
    foreign_keys: list[ForeignKey] = field(default_factory=list)

    @property
    def primary_key(self) -> list[str]:
        return [c.name for c in sorted((c for c in self.columns if c.pk), key=lambda c: c.pk)]


@dataclass
class DatabaseSchema:
    db_id: str
    path: str
    tables: list[Table]

    def table_columns(self) -> dict[str, list[str]]:
        return {t.name: [c.name for c in t.columns] for t in self.tables}

    def table(self, name: str) -> Table | None:
        for t in self.tables:
            if t.name.lower() == name.lower():
                return t
        return None


def connect_readonly(db_path: Path | str) -> sqlite3.Connection:
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.execute("PRAGMA query_only = ON")
    return con


_CACHE: dict[tuple, DatabaseSchema] = {}


def extract_schema(db_path: Path | str, db_id: str | None = None) -> DatabaseSchema:
    db_path = Path(db_path)
    st = os.stat(db_path)
    key = (str(db_path.resolve()), st.st_mtime_ns, st.st_size)
    if key in _CACHE:
        return _CACHE[key]
    con = connect_readonly(db_path)
    con.text_factory = lambda b: b.decode("utf-8", errors="replace")
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid")]
        tables = []
        for name in names:
            q = quote_ident_always(name)
            cols = [Column(name=r[1], type=(r[2] or "").upper(), notnull=bool(r[3]), pk=int(r[5]))
                    for r in con.execute(f"PRAGMA table_info({q})")]
            fk_groups: dict[int, ForeignKey] = {}
            for r in con.execute(f"PRAGMA foreign_key_list({q})"):
                fid, _seq, ref_table, from_col, to_col = r[0], r[1], r[2], r[3], r[4]
                fk = fk_groups.setdefault(fid, ForeignKey([], ref_table, []))
                fk.from_columns.append(from_col)
                fk.to_columns.append(to_col)  # may be None => references ref_table's PK
            fks = [fk_groups[k] for k in sorted(fk_groups)]
            tables.append(Table(name=name, columns=cols, foreign_keys=fks))
    finally:
        con.close()
    schema = DatabaseSchema(db_id=db_id or db_path.stem, path=str(db_path), tables=tables)
    _CACHE[key] = schema
    return schema


def quote_ident_always(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def sample_values(db_path: Path | str, schema: DatabaseSchema, n: int = 3) -> dict[str, dict[str, list]]:
    """Deterministic sample values: first n distinct non-null values in storage (rowid) order.

    Values are never selected using gold SQL or gold answers.
    """
    out: dict[str, dict[str, list]] = {}
    con = connect_readonly(db_path)
    con.text_factory = lambda b: b.decode("utf-8", errors="replace")
    try:
        for t in schema.tables:
            out[t.name] = {}
            for c in t.columns:
                sql = (f"SELECT DISTINCT {quote_ident_always(c.name)} FROM {quote_ident_always(t.name)} "
                       f"WHERE {quote_ident_always(c.name)} IS NOT NULL LIMIT {int(n)}")
                try:
                    vals = [r[0] for r in con.execute(sql).fetchall()]
                except sqlite3.Error:
                    vals = []
                out[t.name][c.name] = [v if not isinstance(v, bytes) else "<blob>" for v in vals]
    finally:
        con.close()
    return out


def _fmt_value(v) -> str:
    if isinstance(v, str):
        v = v if len(v) <= 40 else v[:37] + "..."
        return "'" + v.replace("'", "''") + "'"
    return str(v)


def render_ddl(schema: DatabaseSchema, aliases: dict | None = None,
               samples: dict[str, dict[str, list]] | None = None) -> str:
    """Regenerated, normalized CREATE TABLE statements (deterministic order = sqlite_master order)."""
    blocks = []
    for t in schema.tables:
        lines = []
        single_pk = t.primary_key if len(t.primary_key) == 1 else []
        col_alias = (aliases or {}).get("columns", {}).get(t.name, {})
        for c in t.columns:
            parts = [quote_ident(c.name)]
            if c.type:
                parts.append(c.type)
            if c.name in single_pk:
                parts.append("PRIMARY KEY")
            elif c.notnull:
                parts.append("NOT NULL")
            comment = []
            if c.name in col_alias:
                comment.append(f"alias: {col_alias[c.name]}")
            if samples is not None:
                vals = samples.get(t.name, {}).get(c.name, [])
                if vals:
                    comment.append("examples: " + ", ".join(_fmt_value(v) for v in vals))
            lines.append(("    " + " ".join(parts), comment))
        if len(t.primary_key) > 1:
            lines.append(("    PRIMARY KEY (" + ", ".join(quote_ident(c) for c in t.primary_key) + ")", []))
        for fk in t.foreign_keys:
            to_cols = [c for c in fk.to_columns if c]
            ref = quote_ident(fk.ref_table) + (" (" + ", ".join(quote_ident(c) for c in to_cols) + ")"
                                               if to_cols else "")
            lines.append(("    FOREIGN KEY (" + ", ".join(quote_ident(c) for c in fk.from_columns)
                          + ") REFERENCES " + ref, []))
        body = []
        for i, (text, comment) in enumerate(lines):
            sep = "," if i < len(lines) - 1 else ""
            body.append(text + sep + (("  -- " + "; ".join(comment)) if comment else ""))
        header = f"CREATE TABLE {quote_ident(t.name)} ("
        table_alias = (aliases or {}).get("tables", {}).get(t.name)
        if table_alias:
            header += f"  -- alias: {table_alias}"
        blocks.append(header + "\n" + "\n".join(body) + "\n);")
    return "\n\n".join(blocks)


def render_compact(schema: DatabaseSchema, aliases: dict | None = None,
                   samples: dict[str, dict[str, list]] | None = None) -> str:
    lines = []
    for t in schema.tables:
        cols = []
        col_alias = (aliases or {}).get("columns", {}).get(t.name, {})
        for c in t.columns:
            s = quote_ident(c.name)
            if c.name in col_alias:
                s += f" [alias: {col_alias[c.name]}]"
            if samples is not None and samples.get(t.name, {}).get(c.name):
                s += " (e.g. " + ", ".join(_fmt_value(v) for v in samples[t.name][c.name]) + ")"
            cols.append(s)
        name = quote_ident(t.name)
        ta = (aliases or {}).get("tables", {}).get(t.name)
        if ta:
            name += f" [alias: {ta}]"
        lines.append(f"{name}({', '.join(cols)})")
    fks = []
    for t in schema.tables:
        for fk in t.foreign_keys:
            to_cols = [c for c in fk.to_columns if c] or ["<pk>"]
            fks.append(f"{quote_ident(t.name)}.({', '.join(map(quote_ident, fk.from_columns))}) -> "
                       f"{quote_ident(fk.ref_table)}.({', '.join(map(quote_ident, to_cols))})")
    out = "\n".join(lines)
    if fks:
        out += "\nForeign keys:\n" + "\n".join(fks)
    return out


def schema_aliases(schema: DatabaseSchema) -> dict:
    return build_alias_map(schema.table_columns())


def render_alias_block(aliases: dict) -> str:
    """Explicit original-identifier -> normalized-alias listing for the schema_normalized prompt."""
    lines = []
    for orig, alias in sorted(aliases.get("tables", {}).items()):
        lines.append(f"Table  {orig}  ->  normalized alias: {alias}")
    for table, cols in sorted(aliases.get("columns", {}).items()):
        for orig, alias in sorted(cols.items()):
            lines.append(f"Column {table}.{orig}  ->  normalized alias: {alias}")
    return "\n".join(lines)


def render_schema(schema: DatabaseSchema, fmt: str = "ddl", aliases: dict | None = None,
                  samples: dict | None = None) -> str:
    if fmt == "ddl":
        return render_ddl(schema, aliases, samples)
    if fmt == "compact":
        return render_compact(schema, aliases, samples)
    raise ValueError(f"Unknown schema format {fmt!r}")

"""OPTIONAL database-engine intervention: Turkish-aware SQL functions.

TR_LOWER(x), TR_UPPER(x) and the TR_NOCASE collation can be registered on a connection.
They are NOT used in the main prompt-only experiments; they exist for a separate,
explicitly labelled engine-intervention experiment (prompt method must then mention them).
"""
from __future__ import annotations

import sqlite3

from trsql.database.normalization import tr_lower, tr_upper


def _tr_nocase(a: str, b: str) -> int:
    ka, kb = tr_lower(a), tr_lower(b)
    return (ka > kb) - (ka < kb)


def register_turkish_functions(con: sqlite3.Connection) -> None:
    con.create_function("TR_LOWER", 1, tr_lower, deterministic=True)
    con.create_function("TR_UPPER", 1, tr_upper, deterministic=True)
    con.create_collation("TR_NOCASE", _tr_nocase)

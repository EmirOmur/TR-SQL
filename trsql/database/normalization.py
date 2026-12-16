"""Unicode / Turkish text utilities.

Three DIFFERENT operations are provided and must not be confused:

* `nfc()`              - Unicode canonical composition (NFC). Changes code points, never letters.
* `ascii_transliterate()` - Turkish-aware ASCII transliteration (ç->c, ğ->g, ı->i, İ->I, ş->s, â->a ...).
* `tr_lower()/tr_upper()` - Turkish-aware case mapping (I->ı, İ->i, i->İ, ı->I).

Schema-name normalization (`build_alias_map`) produces ASCII aliases for display in
prompts only. Actual database identifiers are never modified.
"""
from __future__ import annotations

import re
import unicodedata

TR_ASCII_MAP = {
    "ç": "c", "Ç": "C", "ğ": "g", "Ğ": "G", "ı": "i", "I": "I", "i": "i", "İ": "I",
    "ö": "o", "Ö": "O", "ş": "s", "Ş": "S", "ü": "u", "Ü": "U",
    "â": "a", "Â": "A", "î": "i", "Î": "I", "û": "u", "Û": "U",
}
_TR_TRANS = str.maketrans({k: v for k, v in TR_ASCII_MAP.items() if len(k) == 1})


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def ascii_transliterate(text: str) -> str:
    """NFC -> explicit Turkish map -> strip remaining combining marks (NFKD)."""
    text = nfc(text).translate(_TR_TRANS)
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def tr_lower(text: str | None) -> str | None:
    if text is None:
        return None
    return nfc(text).replace("I", "ı").replace("İ", "i").lower()


def tr_upper(text: str | None) -> str | None:
    if text is None:
        return None
    return nfc(text).replace("i", "İ").replace("ı", "I").upper()


_NON_IDENT = re.compile(r"[^0-9A-Za-z_]")


def normalize_identifier(name: str) -> str:
    """ASCII alias for a Turkish identifier: başlangıç_noktası -> baslangic_noktasi.

    Case is preserved (İ -> I, ı -> i). Characters outside [A-Za-z0-9_] become '_'.
    """
    alias = _NON_IDENT.sub("_", ascii_transliterate(name))
    if alias and alias[0].isdigit():
        alias = "_" + alias
    return alias


def needs_alias(name: str) -> bool:
    return normalize_identifier(name) != name


def build_alias_map(tables: dict[str, list[str]]) -> dict:
    """Create aliases for table and column names that are not plain ASCII.

    `tables` maps table name -> list of column names.
    Returns {"tables": {orig: alias}, "columns": {table: {orig: alias}}, "collisions": [...]}.
    Collisions (two originals mapping to the same alias in one scope, or an alias equal to
    another existing identifier) are resolved deterministically with a numeric suffix and reported.
    """
    collisions = []

    def assign(names: list[str], scope: str) -> dict[str, str]:
        taken = {n.lower() for n in names if not needs_alias(n)}
        out: dict[str, str] = {}
        for n in sorted(names):
            if not needs_alias(n):
                continue
            base = normalize_identifier(n)
            alias, k = base, 1
            while alias.lower() in taken:
                k += 1
                alias = f"{base}_{k}"
            if alias != base:
                collisions.append({"scope": scope, "original": n, "base_alias": base, "resolved_alias": alias})
            taken.add(alias.lower())
            out[n] = alias
        return out

    table_aliases = assign(list(tables), "tables")
    column_aliases = {t: assign(cols, f"columns:{t}") for t, cols in tables.items()}
    return {"tables": table_aliases, "columns": {t: m for t, m in column_aliases.items() if m},
            "collisions": collisions}

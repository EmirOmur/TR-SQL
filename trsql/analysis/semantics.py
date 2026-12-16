"""Turkish string semantics in the CURRENT SQLite runtime. All outcomes below are measured, not assumed."""
from __future__ import annotations

import sqlite3
import unicodedata
from pathlib import Path

from trsql.database.normalization import ascii_transliterate, tr_lower, tr_upper
from trsql.database.turkish_functions import register_turkish_functions
from trsql.utils.repro import now_iso

WORDS = ["I", "İ", "i", "ı", "İSTANBUL", "IĞDIR", "İzmir", "IZBAN", "İZBAN", "Çankaya", "Şişli", "Gölbaşı"]

PAIR_TESTS = [
    ("İSTANBUL", "istanbul"), ("İSTANBUL", "İstanbul"), ("IĞDIR", "ığdır"), ("IĞDIR", "iğdir"),
    ("İzmir", "izmir"), ("İzmir", "IZMIR"), ("IZBAN", "İZBAN"), ("IZBAN", "izban"), ("IZBAN", "ızban"),
    ("Çankaya", "çankaya"), ("Çankaya", "CANKAYA"), ("Şişli", "ŞİŞLİ"), ("Şişli", "sisli"),
    ("Gölbaşı", "GÖLBAŞI"), ("Gölbaşı", "golbasi"),
]


def run_diagnostics() -> dict:
    con = sqlite3.connect(":memory:")
    rows = []
    for w in WORDS:
        lo, up = con.execute("SELECT LOWER(?), UPPER(?)", (w, w)).fetchone()
        rows.append({"value": w, "sqlite_lower": lo, "sqlite_upper": up, "python_lower": w.lower(),
                     "python_upper": w.upper(), "turkish_lower": tr_lower(w), "turkish_upper": tr_upper(w),
                     "ascii_transliteration": ascii_transliterate(w),
                     "sqlite_lower_is_turkish_correct": lo == tr_lower(w),
                     "sqlite_upper_is_turkish_correct": up == tr_upper(w)})
    pairs = []
    for a, b in PAIR_TESTS:
        r = con.execute("SELECT ? = ?, ? = ? COLLATE NOCASE, ? LIKE ?, LOWER(?) = LOWER(?), UPPER(?) = UPPER(?)",
                        (a, b, a, b, a, b, a, b, a, b)).fetchone()
        pairs.append({"stored": a, "query": b, "eq": bool(r[0]), "nocase": bool(r[1]), "like": bool(r[2]),
                      "lower_eq": bool(r[3]), "upper_eq": bool(r[4]),
                      "turkish_casefold_eq": tr_lower(a) == tr_lower(b),
                      "ascii_fold_eq": ascii_transliterate(a).lower() == ascii_transliterate(b).lower()})
    nfc = unicodedata.normalize("NFC", "Gölbaşı")
    nfd = unicodedata.normalize("NFD", "Gölbaşı")
    r = con.execute("SELECT ? = ?, length(?), length(?), ? LIKE ?", (nfc, nfd, nfc, nfd, nfc, nfd)).fetchone()
    norm = {"nfc_eq_nfd": bool(r[0]), "len_nfc": r[1], "len_nfd": r[2], "like_nfc_nfd": bool(r[3]),
            "nfc_codepoints": [hex(ord(c)) for c in nfc], "nfd_codepoints": [hex(ord(c)) for c in nfd]}
    # experimental engine intervention (separate from the prompt-only experiments)
    con2 = sqlite3.connect(":memory:")
    register_turkish_functions(con2)
    eng = []
    for a, b in PAIR_TESTS:
        r = con2.execute("SELECT TR_LOWER(?) = TR_LOWER(?), ? = ? COLLATE TR_NOCASE", (a, b, a, b)).fetchone()
        eng.append({"stored": a, "query": b, "tr_lower_eq": bool(r[0]), "tr_nocase": bool(r[1])})
    con.close()
    con2.close()
    return {"created": now_iso(), "sqlite_version": sqlite3.sqlite_version, "case_mapping": rows,
            "pair_matching": pairs, "unicode_normalization": norm, "engine_intervention_tr_functions": eng}


def write_report(path: Path) -> dict:
    d = run_diagnostics()
    b = lambda x: "✔" if x else "✘"  # noqa: E731
    L = ["# Turkish string semantics in SQLite (measured)", "",
         f"Generated: {d['created']} — SQLite runtime **{d['sqlite_version']}** (Python `sqlite3`, no ICU extension).",
         "", "All values below were produced by executing the queries in this runtime.", "",
         "## Case mapping", "",
         "| value | SQLite LOWER | SQLite UPPER | Turkish lower | Turkish upper | ASCII translit. | LOWER ok? | UPPER ok? |",
         "|---|---|---|---|---|---|---|---|"]
    for r in d["case_mapping"]:
        L.append(f"| {r['value']} | {r['sqlite_lower']} | {r['sqlite_upper']} | {r['turkish_lower']} | "
                 f"{r['turkish_upper']} | {r['ascii_transliteration']} | {b(r['sqlite_lower_is_turkish_correct'])} | "
                 f"{b(r['sqlite_upper_is_turkish_correct'])} |")
    L += ["", "## Matching a stored value against a query literal", "",
          "| stored | query | `=` | `COLLATE NOCASE` | `LIKE` | `LOWER()=LOWER()` | `UPPER()=UPPER()` | Turkish casefold | ASCII fold |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in d["pair_matching"]:
        L.append(f"| {r['stored']} | {r['query']} | {b(r['eq'])} | {b(r['nocase'])} | {b(r['like'])} | "
                 f"{b(r['lower_eq'])} | {b(r['upper_eq'])} | {b(r['turkish_casefold_eq'])} | {b(r['ascii_fold_eq'])} |")
    n = d["unicode_normalization"]
    L += ["", "## Unicode normalization", "",
          f"* 'Gölbaşı' NFC vs NFD equal under `=`: **{n['nfc_eq_nfd']}**; LIKE: **{n['like_nfc_nfd']}**",
          f"* `length()` NFC = {n['len_nfc']}, NFD = {n['len_nfd']}", "",
          "## Experimental engine intervention (NOT part of the prompt-only ablation)", "",
          "| stored | query | TR_LOWER()= | COLLATE TR_NOCASE |", "|---|---|---|---|"]
    for r in d["engine_intervention_tr_functions"]:
        L.append(f"| {r['stored']} | {r['query']} | {b(r['tr_lower_eq'])} | {b(r['tr_nocase'])} |")
    L += ["", "## Interpretation", "",
          "* SQLite's built-in `LOWER/UPPER`, `LIKE` and `NOCASE` fold only ASCII A–Z (see the rows above). Non-ASCII "
          "Turkish letters (Ç, Ğ, Ö, Ş, Ü, İ, ı) are left unchanged, and `I` is lowered to `i` (not `ı`).",
          "* Consequently a query such as `LOWER(ad) = 'izmir'` cannot match a stored 'İZMİR', and `LIKE 'izban'` does "
          "match 'IZBAN' only because both letters are ASCII.",
          "* NFC and NFD forms of the same word are different strings for SQLite.",
          "* The evaluator compares results exactly; it does not fold case or transliterate, so these effects are "
          "visible in execution accuracy.", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return d

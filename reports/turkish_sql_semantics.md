# Turkish string semantics in SQLite (measured)

Generated: 2026-12-14T17:32:29+00:00 — SQLite runtime **3.51.2** (Python `sqlite3`, no ICU extension).

All values below were produced by executing the queries in this runtime.

## Case mapping

| value | SQLite LOWER | SQLite UPPER | Turkish lower | Turkish upper | ASCII translit. | LOWER ok? | UPPER ok? |
|---|---|---|---|---|---|---|---|
| I | i | I | ı | I | I | ✘ | ✔ |
| İ | İ | İ | i | İ | I | ✘ | ✔ |
| i | i | I | i | İ | i | ✔ | ✘ |
| ı | ı | ı | ı | I | i | ✔ | ✘ |
| İSTANBUL | İstanbul | İSTANBUL | istanbul | İSTANBUL | ISTANBUL | ✘ | ✔ |
| IĞDIR | iĞdir | IĞDIR | ığdır | IĞDIR | IGDIR | ✘ | ✔ |
| İzmir | İzmir | İZMIR | izmir | İZMİR | Izmir | ✘ | ✘ |
| IZBAN | izban | IZBAN | ızban | IZBAN | IZBAN | ✘ | ✔ |
| İZBAN | İzban | İZBAN | izban | İZBAN | IZBAN | ✘ | ✔ |
| Çankaya | Çankaya | ÇANKAYA | çankaya | ÇANKAYA | Cankaya | ✘ | ✔ |
| Şişli | Şişli | ŞIşLI | şişli | ŞİŞLİ | Sisli | ✘ | ✘ |
| Gölbaşı | gölbaşı | GöLBAşı | gölbaşı | GÖLBAŞI | Golbasi | ✔ | ✘ |

## Matching a stored value against a query literal

| stored | query | `=` | `COLLATE NOCASE` | `LIKE` | `LOWER()=LOWER()` | `UPPER()=UPPER()` | Turkish casefold | ASCII fold |
|---|---|---|---|---|---|---|---|---|
| İSTANBUL | istanbul | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| İSTANBUL | İstanbul | ✘ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| IĞDIR | ığdır | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| IĞDIR | iğdir | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ |
| İzmir | izmir | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| İzmir | IZMIR | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ |
| IZBAN | İZBAN | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ |
| IZBAN | izban | ✘ | ✔ | ✔ | ✔ | ✔ | ✘ | ✔ |
| IZBAN | ızban | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| Çankaya | çankaya | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| Çankaya | CANKAYA | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ |
| Şişli | ŞİŞLİ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| Şişli | sisli | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ |
| Gölbaşı | GÖLBAŞI | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| Gölbaşı | golbasi | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ |

## Unicode normalization

* 'Gölbaşı' NFC vs NFD equal under `=`: **False**; LIKE: **False**
* `length()` NFC = 7, NFD = 9

## Experimental engine intervention (NOT part of the prompt-only ablation)

| stored | query | TR_LOWER()= | COLLATE TR_NOCASE |
|---|---|---|---|
| İSTANBUL | istanbul | ✔ | ✔ |
| İSTANBUL | İstanbul | ✔ | ✔ |
| IĞDIR | ığdır | ✔ | ✔ |
| IĞDIR | iğdir | ✘ | ✘ |
| İzmir | izmir | ✔ | ✔ |
| İzmir | IZMIR | ✘ | ✘ |
| IZBAN | İZBAN | ✘ | ✘ |
| IZBAN | izban | ✘ | ✘ |
| IZBAN | ızban | ✔ | ✔ |
| Çankaya | çankaya | ✔ | ✔ |
| Çankaya | CANKAYA | ✘ | ✘ |
| Şişli | ŞİŞLİ | ✔ | ✔ |
| Şişli | sisli | ✘ | ✘ |
| Gölbaşı | GÖLBAŞI | ✔ | ✔ |
| Gölbaşı | golbasi | ✘ | ✘ |

## Interpretation

* SQLite's built-in `LOWER/UPPER`, `LIKE` and `NOCASE` fold only ASCII A–Z (see the rows above). Non-ASCII Turkish letters (Ç, Ğ, Ö, Ş, Ü, İ, ı) are left unchanged, and `I` is lowered to `i` (not `ı`).
* Consequently a query such as `LOWER(ad) = 'izmir'` cannot match a stored 'İZMİR', and `LIKE 'izban'` does match 'IZBAN' only because both letters are ASCII.
* NFC and NFD forms of the same word are different strings for SQLite.
* The evaluator compares results exactly; it does not fold case or transliterate, so these effects are visible in execution accuracy.


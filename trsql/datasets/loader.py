"""Dataset ingestion: Spider-500 JSONL and the native Turkish Excel workbook.

Both datasets are converted to a common record representation:

    id, dataset, db_id, question_en, question_tr, gold_sql, difficulty, source_category,
    tags, verification_status, reviewer, review_notes, source_metadata, authoring_metadata

`authoring_metadata` holds diagnostic fields (plan_hedef, plan_veri, plan_tablolar, plan_ipucu_sql)
that MUST NOT be shown to evaluated models. The prompt builder never reads it.
"""
from __future__ import annotations

import unicodedata
from pathlib import Path

from trsql.utils.config import resolve_path
from trsql.utils.io import read_jsonl

NATIVE_COLUMNS = ["id", "db_id", "kategori", "zorluk", "plan_hedef", "plan_veri", "soru", "sql",
                  "etiketler", "yazan", "dogrulayan", "not", "plan_tablolar", "plan_ipucu_sql"]
NATIVE_HIDDEN_FIELDS = ["plan_hedef", "plan_veri", "plan_tablolar", "plan_ipucu_sql"]
SPIDER_REQUIRED = ["id", "source_index", "db_id", "question_en", "question_tr", "gold_sql",
                   "translation_status", "reviewer", "review_notes", "difficulty"]


def _clean_cell(value):
    """Excel null handling: None stays None, never the literal string 'nan'."""
    if value is None:
        return None
    if isinstance(value, float) and value != value:  # NaN
        return None
    if isinstance(value, str):
        return value if value.strip() != "" else None
    return value


def _as_text(value):
    value = _clean_cell(value)
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


def split_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [t.strip() for t in str(raw).split(",") if t.strip()]


def load_spider_500(path: Path | str) -> list[dict]:
    path = resolve_path(path)
    raw = read_jsonl(path)
    records = []
    for r in raw:
        missing = [k for k in SPIDER_REQUIRED if k not in r]
        if missing:
            raise ValueError(f"{path}: record {r.get('id')} missing fields {missing}")
        reviewer = r.get("reviewer") or None
        records.append({
            "id": r["id"],
            "dataset": "spider_500",
            "db_id": r["db_id"],
            "question_en": r["question_en"],
            "question_tr": r["question_tr"] or None,
            "gold_sql": r["gold_sql"],
            "difficulty": r["difficulty"],
            "source_category": None,
            "tags": [],
            # Translation verification: only a named reviewer + reviewed status counts as verified.
            "verification_status": "human_verified" if (reviewer and r["translation_status"] in ("reviewed", "human_verified"))
            else "unverified",
            "translation_status": r["translation_status"],
            "reviewer": reviewer,
            "review_notes": r.get("review_notes") or None,
            "source_metadata": {"source_file": path.name, "source_index": r["source_index"],
                                "source_split": "spider_dev"},
            "authoring_metadata": {},
        })
    return records


def load_native_workbook(path: Path | str, sheet: str = "sorular") -> tuple[list[dict], dict]:
    """Load the native benchmark sheet. Returns (records, workbook_info).

    Only the `sorular` sheet is imported as benchmark questions. The `örnekler`
    (examples), `imla_değişiklikleri` (spelling corrections) and `nasıl` (instructions)
    sheets are documented in `workbook_info` but never imported as test questions.
    """
    import openpyxl

    path = resolve_path(path)
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    if sheet not in wb.sheetnames:
        raise ValueError(f"Sheet {sheet!r} not found in {path.name}; sheets={wb.sheetnames}")
    ws = wb[sheet]
    rows = list(ws.iter_rows(values_only=True))
    header = [(_as_text(h) or "").strip() for h in rows[0]]
    missing = [c for c in NATIVE_COLUMNS if c not in header]
    if missing:
        raise ValueError(f"{path.name}:{sheet} missing columns {missing}")
    records = []
    for excel_row, values in enumerate(rows[1:], start=2):
        cells = dict(zip(header, values))
        if all(_clean_cell(v) is None for v in values):
            continue
        reviewer = _as_text(cells.get("dogrulayan"))
        records.append({
            "id": _as_text(cells["id"]),
            "dataset": "native_200",
            "db_id": _as_text(cells["db_id"]),
            "question_en": None,
            "question_tr": _as_text(cells["soru"]),
            "gold_sql": _as_text(cells["sql"]),
            "difficulty": _as_text(cells["zorluk"]),
            "source_category": _as_text(cells["kategori"]),
            "tags": split_tags(_as_text(cells["etiketler"])),
            # `dogrulayan` names the human reviewer (a person other than the author `yazan`) who checked
            # the question and its gold SQL; empty => unverified.
            "verification_status": "human_verified" if reviewer else "unverified",
            "translation_status": None,
            "reviewer": reviewer,
            "review_notes": _as_text(cells.get("not")),
            "source_metadata": {"source_file": path.name, "sheet": sheet, "excel_row": excel_row,
                                "author": _as_text(cells.get("yazan")),
                                "raw_tags": _as_text(cells["etiketler"])},
            "authoring_metadata": {k: _as_text(cells.get(k)) for k in NATIVE_HIDDEN_FIELDS},
        })
    info = {"sheets": wb.sheetnames, "imported_sheet": sheet,
            "non_imported_sheets": [s for s in wb.sheetnames if s != sheet]}
    examples = []
    if "örnekler" in wb.sheetnames:
        ex_rows = list(wb["örnekler"].iter_rows(values_only=True))
        ex_header = [(_as_text(h) or "") for h in ex_rows[0]]
        for vals in ex_rows[1:]:
            if all(_clean_cell(v) is None for v in vals):
                continue
            examples.append({k: _as_text(v) for k, v in zip(ex_header, vals)})
    info["examples_sheet_rows"] = len(examples)
    info["examples"] = examples
    if "imla_değişiklikleri" in wb.sheetnames:
        info["spelling_change_rows"] = sum(
            1 for vals in list(wb["imla_değişiklikleri"].iter_rows(values_only=True))[1:]
            if any(_clean_cell(v) is not None for v in vals))
    if "nasıl" in wb.sheetnames:
        info["instructions"] = [_as_text(v[0]) for v in wb["nasıl"].iter_rows(values_only=True)
                                if v and _clean_cell(v[0]) is not None]
    wb.close()
    return records, info


def question_for(record: dict, language: str) -> str:
    key = {"en": "question_en", "tr": "question_tr"}[language]
    q = record.get(key)
    if not q:
        raise ValueError(f"{record['id']} has no {language} question")
    return q


def nfc(text: str | None) -> str | None:
    return None if text is None else unicodedata.normalize("NFC", text)

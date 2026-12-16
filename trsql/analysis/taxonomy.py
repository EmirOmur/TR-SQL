"""Hierarchical error taxonomy + PROVISIONAL automatic pre-labelling (annotation aid only).

Automatic labels are never presented as human labels: they are stored in a separate
`auto_suggestion` column and are NOT copied into annotator files' label columns.
"""
from __future__ import annotations

import re

TAXONOMY = {
    "L1_MORPHOLOGY": ("linguistic", "Failure attributable to Turkish inflectional/derivational morphology "
                                    "(e.g. 'ilçelerindeki' not linked to ilçe)."),
    "L2_SCHEMA_LINKING": ("linguistic", "Wrong table/column chosen for a question phrase, without evidence "
                                        "that morphology is the cause."),
    "L3_SEMANTIC_MISINTERPRETATION": ("linguistic", "Question meaning misread (paraphrase, comparative, "
                                                    "superlative, negation, scope)."),
    "D1_CASE_FOLDING": ("database", "Wrong handling of letter case, incl. dotted/dotless I (I/ı, İ/i), "
                                    "LOWER/UPPER/NOCASE/LIKE on Turkish text."),
    "D2_VALUE_MATCHING": ("database", "Literal does not match the stored value (spelling variant, ASCII vs "
                                      "Turkish letters, partial vs exact match, wrong literal)."),
    "D3_UNICODE_ENCODING": ("database", "Unicode normalisation (NFC/NFD), encoding or invisible-character issue."),
    "S1_JOIN_ERROR": ("sql", "Missing/extra/wrong join or join condition."),
    "S2_AGGREGATION_ERROR": ("sql", "Wrong aggregate function, GROUP BY or HAVING."),
    "S3_PREDICATE_ERROR": ("sql", "Wrong WHERE predicate (operator, column, boundary) not due to D1/D2."),
    "S4_COMPLEX_SQL_ERROR": ("sql", "Error in nesting, set operations, correlated subqueries, CTEs."),
    "S5_SYNTAX_ERROR": ("sql", "SQL does not parse / is not valid SQLite."),
    "S6_HALLUCINATED_IDENTIFIER": ("sql", "Table/column that does not exist in the schema."),
    "S7_ORDERING_LIMIT_ERROR": ("sql", "Wrong ORDER BY direction/key or LIMIT."),
    "S8_DISTINCT_DUPLICATION_ERROR": ("sql", "Missing/extra DISTINCT or duplicate handling."),
    "B1_BENCHMARK_ERROR": ("other", "Gold SQL/question is wrong or ambiguous; prediction is defensible."),
    "I1_INFRASTRUCTURE_ERROR": ("other", "Inference/runtime failure, empty output, truncation."),
    "O1_OTHER": ("other", "Error that fits no category above."),
    "U1_UNCERTAIN": ("other", "Annotator cannot determine the error."),
}
LABELS = list(TAXONOMY)
CONFIDENCE = ["high", "medium", "low"]
TURKISH_SPECIAL = set("çÇğĞıİöÖşŞüÜ")


def auto_suggest(pred: dict) -> list[str]:
    """Provisional, rule-based hints derived from observable execution facts only."""
    st = pred.get("execution_status")
    out = []
    if st == "MODEL_ERROR":
        return ["I1_INFRASTRUCTURE_ERROR"]
    if st == "SQL_EXTRACTION_ERROR":
        return ["I1_INFRASTRUCTURE_ERROR"]
    if st == "SQL_SYNTAX_ERROR":
        return ["S5_SYNTAX_ERROR"]
    if st in ("UNKNOWN_TABLE", "UNKNOWN_COLUMN"):
        out.append("S6_HALLUCINATED_IDENTIFIER")
    gold, sql = pred.get("gold_sql") or "", pred.get("predicted_sql") or ""
    if sql:
        gl = re.findall(r"'((?:[^']|'')*)'", gold)
        pl = re.findall(r"'((?:[^']|'')*)'", sql)
        if gl and pl and set(gl) != set(pl):
            if {g.casefold() for g in gl} & {p.casefold() for p in pl} or any(
                    set(x) & TURKISH_SPECIAL for x in gl + pl):
                out.append("D1_CASE_FOLDING?")
            out.append("D2_VALUE_MATCHING?")
        if re.search(r"\b(lower|upper)\s*\(|collate\s+nocase", sql, re.I):
            out.append("D1_CASE_FOLDING?")
        if gold.lower().count(" join ") != sql.lower().count(" join "):
            out.append("S1_JOIN_ERROR?")
        if ("order by" in gold.lower()) != ("order by" in sql.lower()) or \
                ("limit" in gold.lower()) != ("limit" in sql.lower()):
            out.append("S7_ORDERING_LIMIT_ERROR?")
        if ("distinct" in gold.lower()) != ("distinct" in sql.lower()):
            out.append("S8_DISTINCT_DUPLICATION_ERROR?")
    return list(dict.fromkeys(out)) or ["U1_UNCERTAIN?"]


def guidelines_markdown() -> str:
    L = ["# Error annotation guidelines (TR-SQL)", "",
         "Annotate each failed prediction independently. Do not consult the other annotator. Model identity and",
         "experimental condition are hidden on purpose. The `auto_suggestion` column is a PROVISIONAL rule-based",
         "hint and must not be copied without checking.", "",
         "## Fields", "",
         "* **primary_error** — exactly one label (the error that, if fixed, would most likely make the query correct).",
         "* **secondary_errors** — zero or more further labels, comma separated.",
         "* **root_cause_confidence** — high / medium / low, for the *root cause* claim (esp. L1/L2/D1).",
         "* **annotation_notes** — evidence; required for L1, D1, D3, B1 and U1.", "",
         "## Observable error vs hypothesised root cause", "",
         "An incorrect column selection is an observable *schema-linking* error (L2). Label **L1_MORPHOLOGY** only if",
         "there is linguistic evidence: e.g. the question uses an inflected form (ilçelerindeki, durağından) whose",
         "stem matches the correct identifier, the model picked a different identifier, and — when a paired English",
         "question exists — the English version was answered correctly. Otherwise use L2 with medium/low confidence.",
         "", "## Categories", ""]
    examples = {
        "L1_MORPHOLOGY": ("'Eczanelerin bulunduğu ilçeler' → model uses column `eczane_adı` as an ilçe filter; EN "
                          "paired question correct.", "Wrong column chosen but the question has no inflected form "
                          "pointing to it → L2."),
        "L2_SCHEMA_LINKING": ("Question asks 'hat adı', model selects `hat_no`.", "Column does not exist at all → S6."),
        "L3_SEMANTIC_MISINTERPRETATION": ("'en az' interpreted as MAX; 'hiçbir ... olmayan' ignored.",
                                          "Correct meaning but wrong operator syntax → S3."),
        "D1_CASE_FOLDING": ("Gold `= 'IZBAN'`, model `= 'İZBAN'` or `LOWER(x) = 'izban'`.",
                            "Model writes 'Izbn' (typo) → D2."),
        "D2_VALUE_MATCHING": ("Gold `LIKE '%BARIŞ%' OR LIKE '%BARIS%'`, model only `'%BARIŞ%'`; "
                              "'Karşıyaka' vs stored 'KARŞIYAKA' where case is not the only difference.",
                              "Only the case differs → D1."),
        "D3_UNICODE_ENCODING": ("Literal typed in NFD (decomposed ü) so equality fails.", "Plain spelling error → D2."),
        "S1_JOIN_ERROR": ("Missing join to `bağlantı_tipi`.", "Join present but filter wrong → S3/D2."),
        "S2_AGGREGATION_ERROR": ("COUNT(*) instead of COUNT(DISTINCT hat_no).", "Wrong DISTINCT in SELECT list → S8."),
        "S3_PREDICATE_ERROR": ("`>` instead of `>=`; wrong year.", "Wrong literal string value → D2."),
        "S4_COMPLEX_SQL_ERROR": ("NOT IN subquery returns NULLs; EXCEPT vs NOT EXISTS semantics.", ""),
        "S5_SYNTAX_ERROR": ("Unbalanced parentheses; MySQL-only function.", "Unknown column → S6."),
        "S6_HALLUCINATED_IDENTIFIER": ("`hat.hat_ismi` does not exist.", "Exists but wrong one → L2."),
        "S7_ORDERING_LIMIT_ERROR": ("ASC instead of DESC; LIMIT 1 missing.", ""),
        "S8_DISTINCT_DUPLICATION_ERROR": ("Duplicate rows because DISTINCT is missing.", ""),
        "B1_BENCHMARK_ERROR": ("Gold SQL ignores a condition stated in the question.",
                               "Prediction is merely different but also wrong → not B1."),
        "I1_INFRASTRUCTURE_ERROR": ("Empty output, truncated at max tokens, HTTP error.", ""),
        "O1_OTHER": ("Anything not covered; explain in notes.", ""),
        "U1_UNCERTAIN": ("Cannot decide after reasonable effort; explain in notes.", ""),
    }
    for k, (group, definition) in TAXONOMY.items():
        pos, neg = examples.get(k, ("", ""))
        L += [f"### {k}  ({group})", "", f"* Definition: {definition}", f"* Positive example: {pos}"]
        if neg:
            L.append(f"* Counterexample / exclusion: {neg}")
        L.append("")
    L += ["## Overlapping errors and primary-error selection", "",
          "1. If the SQL does not execute: S5 (syntax) or S6 (unknown identifier) is primary unless an earlier,",
          "   more fundamental misunderstanding is evident (then L3 primary, S5/S6 secondary).",
          "2. If it executes but the result is wrong, choose the *first* error in this order: L3 > L1/L2 > S1 > D1/D2/D3",
          "   > S3 > S2 > S4 > S8 > S7.",
          "3. Case-only literal differences are D1; any other literal difference is D2.",
          "4. Use B1 only with a concrete note explaining why the gold is wrong; B1 items go to the gold review queue.",
          "5. When unsure between two labels, pick the more observable one (S*/D* over L*) and set confidence low.",
          "", "## Uncertain cases", "",
          "Use U1 rather than guessing. Never leave primary_error empty for a row you have finished; leave the row",
          "entirely empty if you have not annotated it (empty rows are excluded from agreement statistics).", ""]
    return "\n".join(L)

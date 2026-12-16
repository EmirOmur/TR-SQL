"""Prompt construction for zero_shot / few_shot / collation_aware / schema_normalized / combined.

Leakage guarantees (enforced and tested):
* The builder reads ONLY `id`, `db_id` and the selected-language question from a benchmark record.
  It never reads `gold_sql`, `authoring_metadata` (plan_* fields), review notes, tags or categories.
* `check_leakage` asserts that neither the gold SQL nor any hidden authoring field text appears in
  the final prompt.
* Few-shot examples come exclusively from the fixed Spider-train pool.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from trsql.database.schema import (extract_schema, render_alias_block, render_compact, render_schema,
                                   sample_values, schema_aliases)
from trsql.prompting import templates as T

METHODS = {
    # method: (collation instructions, normalized aliases)
    "zero_shot": (False, False),
    "few_shot": (False, False),
    "collation_aware": (True, False),
    "schema_normalized": (False, True),
    "combined": (True, True),
}


class LeakageError(RuntimeError):
    pass


@dataclass
class Prompt:
    text: str
    hash: str
    method: str
    language: str
    few_shot_ids: list = field(default_factory=list)
    alias_collisions: list = field(default_factory=list)
    n_aliases: int = 0


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def check_leakage(prompt_text: str, record: dict) -> None:
    gold = _norm_ws(record.get("gold_sql") or "").rstrip(";").strip()
    text = _norm_ws(prompt_text)
    if gold and len(gold) >= 15 and gold in text:
        raise LeakageError(f"gold SQL of {record['id']} appears in the prompt")
    for k, v in (record.get("authoring_metadata") or {}).items():
        if k == "plan_tablolar":
            # A list of schema table names: every schema-bearing prompt legitimately contains
            # them, so a substring match is not leakage (e.g. tr_093 'askıda_fatura_başvuru').
            continue
        v = _norm_ws(v or "")
        if v and len(v) >= 15 and v in text:
            raise LeakageError(f"hidden authoring field {k} of {record['id']} appears in the prompt")


class PromptBuilder:
    def __init__(self, prompt_cfg: dict, db_path_fn, few_shot_pool: list[dict] | None = None,
                 example_db_path_fn=None):
        self.cfg = prompt_cfg
        self.method = prompt_cfg["method"]
        if self.method not in METHODS:
            raise ValueError(f"unknown prompt method {self.method!r}")
        self.k = int(prompt_cfg.get("few_shot_k") or 0)
        if self.method == "few_shot" and self.k <= 0:
            raise ValueError("few_shot method requires few_shot_k > 0")
        self.db_path_fn = db_path_fn
        self.example_db_path_fn = example_db_path_fn
        self.examples = (few_shot_pool or [])[: self.k] if self.k else []
        if self.k and len(self.examples) < self.k:
            raise ValueError(f"few-shot pool has {len(self.examples)} examples, need {self.k}")
        self._schema_cache: dict[tuple, str] = {}

    def schema_text(self, db_path: Path, db_id: str, with_aliases: bool) -> tuple[str, dict]:
        key = (str(db_path), with_aliases)
        if key in self._schema_cache:
            return self._schema_cache[key]
        schema = extract_schema(db_path, db_id)
        aliases = schema_aliases(schema) if with_aliases else None
        samples = None
        if self.cfg.get("include_sample_values"):
            samples = sample_values(db_path, schema, int(self.cfg.get("sample_values_per_column", 3)))
        text = render_schema(schema, self.cfg.get("schema_format", "ddl"), aliases, samples)
        self._schema_cache[key] = (text, aliases or {})
        return self._schema_cache[key]

    def _example_block(self, language: str) -> str:
        parts = [T.FEW_SHOT_HEADER]
        for i, ex in enumerate(self.examples, 1):
            q = ex.get(f"question_{language}")
            if not q:
                raise ValueError(f"few-shot example {ex['id']} has no {language} question")
            p = self.example_db_path_fn(ex["db_id"])
            ex_schema = render_compact(extract_schema(p, ex["db_id"]))
            parts.append(T.render_example(ex_schema, q, ex["gold_sql"], i))
        return "\n\n".join(parts)

    def build(self, record: dict, language: str) -> Prompt:
        question = record.get(f"question_{language}")
        if not question:
            raise ValueError(f"{record['id']} has no {language} question")
        collation, normalized = METHODS[self.method]
        db_path = self.db_path_fn(record["db_id"])
        schema_text, aliases = self.schema_text(db_path, record["db_id"], normalized)
        sections = [T.BASE_INSTRUCTIONS]
        if collation:
            sections.append(T.COLLATION_INSTRUCTIONS)
        if normalized:
            sections.append(T.NORMALIZATION_INSTRUCTIONS)
        if self.examples:
            sections.append(self._example_block(language))
        sections.append("DATABASE SCHEMA:\n" + schema_text)
        if normalized:
            block = render_alias_block(aliases)
            sections.append("IDENTIFIER ALIASES (original -> normalized):\n" + (block or "(none)"))
        sections.append("QUESTION:\n" + question.strip())
        sections.append("SQL:")
        text = "\n\n".join(sections)
        check_leakage(text, record)
        n_alias = len(aliases.get("tables", {})) + sum(len(v) for v in aliases.get("columns", {}).values())
        return Prompt(text=text, hash=hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], method=self.method,
                      language=language, few_shot_ids=[e["id"] for e in self.examples],
                      alias_collisions=aliases.get("collisions", []), n_aliases=n_alias)

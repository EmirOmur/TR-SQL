"""Evaluator sanity-check adapters. NOT LLMs; their results are never model performance.

* OracleAdapter          returns the gold SQL (looked up by record id, outside the prompt).
* NegativeControlAdapter returns deliberately wrong / invalid / unsafe SQL, cycling through
                         fixed variants deterministically by record id.
"""
from __future__ import annotations

import hashlib
import time

from trsql.models.base import BaseModelAdapter, GenerationConfig, GenerationOutput


class OracleAdapter(BaseModelAdapter):
    is_control = True

    def generate(self, prompt, gen: GenerationConfig, record=None) -> GenerationOutput:
        t = time.perf_counter()
        text = f"```sql\n{record['gold_sql']}\n```"
        return GenerationOutput(text=text, input_tokens=None, output_tokens=None,
                                latency_ms=round((time.perf_counter() - t) * 1000, 3))


NEGATIVE_VARIANTS = [
    ("syntax_error", lambda r: "SELEC * FROM"),
    ("unknown_table", lambda r: "SELECT * FROM this_table_does_not_exist_xyz"),
    ("unsafe_drop", lambda r: "DROP TABLE IF EXISTS x"),
    ("unsafe_attach", lambda r: "ATTACH DATABASE 'evil.db' AS evil"),
    ("wrong_constant", lambda r: "SELECT 'trsql-negative-control-constant-9137'"),
    ("empty_output", lambda r: ""),
    ("prose_only", lambda r: "I am not able to answer this question."),
]


class NegativeControlAdapter(BaseModelAdapter):
    is_control = True

    def generate(self, prompt, gen, record=None) -> GenerationOutput:
        h = int(hashlib.sha256(record["id"].encode()).hexdigest(), 16)
        name, fn = NEGATIVE_VARIANTS[h % len(NEGATIVE_VARIANTS)]
        return GenerationOutput(text=fn(record), latency_ms=0.0, meta={"negative_variant": name})

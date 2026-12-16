"""Evaluator correctness tests (Phase 3).

Covers: equivalent queries, wrong queries, duplicate rows (bag semantics), ordering, empty results,
NULLs, floats, execution errors, timeouts, read-only safety, SQL extraction (markdown fences,
<think> blocks), Turkish text (no case folding), and gold-SQL leakage protection in prompts.
"""
import sqlite3

import pytest

from trsql.database.comparator import compare_results, requires_order
from trsql.database.executor import (SQL_SYNTAX_ERROR, SUCCESS, TIMEOUT, UNKNOWN_COLUMN, UNKNOWN_TABLE,
                                     UNSAFE_QUERY, SafeExecutor)
from trsql.evaluation.extract import extract_sql
from trsql.prompting.builder import LeakageError, PromptBuilder, check_leakage


@pytest.fixture()
def db(tmp_path):
    p = tmp_path / "t.sqlite"
    con = sqlite3.connect(p)
    con.executescript("""
        CREATE TABLE singer(id INTEGER PRIMARY KEY, name TEXT, country TEXT, age INTEGER, score REAL);
        INSERT INTO singer VALUES (1,'Ali','Türkiye',30,1.0),(2,'Ayşe','Türkiye',25,2.5),
                                  (3,'John','USA',40,NULL),(4,'İsmail','Türkiye',25,1.0/3);
        CREATE TABLE şehir(şehir_id INTEGER PRIMARY KEY, ad TEXT);
        INSERT INTO şehir VALUES (1,'İSTANBUL'),(2,'İzmir'),(3,'IĞDIR');
    """)
    con.commit()
    con.close()
    return p


@pytest.fixture()
def ex():
    e = SafeExecutor(timeout_s=2, max_rows=1000)
    yield e
    e.close()


def match(ex, db, gold, pred):
    g, p = ex.execute(db, gold), ex.execute(db, pred)
    assert g.status == SUCCESS, g.error_message
    if p.status != SUCCESS:
        return False, p.status
    c = compare_results(g.rows, p.rows, requires_order(gold), 6, False, len(g.columns), len(p.columns))
    return c.match, c.reason


def test_equivalent_queries_match(ex, db):
    assert match(ex, db, "SELECT count(*) FROM singer", "SELECT COUNT(id) FROM singer")[0]
    assert match(ex, db, "SELECT name FROM singer WHERE age > 26",
                 "SELECT s.name FROM singer AS s WHERE NOT s.age <= 26")[0]
    assert match(ex, db, "SELECT max(age) FROM singer", "SELECT age FROM singer ORDER BY age DESC LIMIT 1")[0]


def test_incorrect_query_does_not_match(ex, db):
    ok, reason = match(ex, db, "SELECT count(*) FROM singer", "SELECT count(*) FROM singer WHERE age > 26")
    assert not ok and reason == "value_mismatch"


def test_duplicate_rows_bag_semantics(ex, db):
    # gold keeps duplicates (25 appears twice); DISTINCT prediction loses multiplicity -> wrong
    ok, reason = match(ex, db, "SELECT age FROM singer WHERE country='Türkiye'",
                       "SELECT DISTINCT age FROM singer WHERE country='Türkiye'")
    assert not ok and reason == "row_count_mismatch"
    assert compare_results([(1,), (1,), (2,)], [(1,), (2,), (2,)], False).match is False


def test_ordering_only_required_when_gold_orders(ex, db):
    # unordered gold: any order accepted
    assert match(ex, db, "SELECT name FROM singer", "SELECT name FROM singer ORDER BY name DESC")[0]
    # ordered gold: order must match
    ok, reason = match(ex, db, "SELECT name FROM singer ORDER BY age, id", "SELECT name FROM singer ORDER BY age DESC")
    assert not ok and reason == "order_mismatch"
    # ORDER BY inside a subquery is not top-level
    assert not requires_order("SELECT name FROM singer WHERE age = (SELECT age FROM singer ORDER BY age LIMIT 1)")


def test_empty_results(ex, db):
    ok, reason = match(ex, db, "SELECT name FROM singer WHERE age > 100", "SELECT name FROM singer WHERE age < 0")
    assert ok and reason == "both_empty"
    assert not match(ex, db, "SELECT name FROM singer WHERE age > 100", "SELECT name FROM singer")[0]


def test_null_and_float_handling():
    assert compare_results([(None,)], [(None,)], False).match
    assert not compare_results([(None,)], [(0,)], False).match
    assert compare_results([(3,)], [(3.0,)], False).match
    assert compare_results([(1 / 3,)], [(0.3333333333,)], False, float_digits=6).match
    assert not compare_results([(0.33,)], [(0.34,)], False).match


def test_column_count_and_order(ex, db):
    ok, reason = match(ex, db, "SELECT name FROM singer", "SELECT name, age FROM singer")
    assert not ok and reason == "column_count_mismatch"
    g = [("Ali", 30)]
    p = [(30, "Ali")]
    assert not compare_results(g, p, False, allow_column_permutation=False).match
    assert compare_results(g, p, False, allow_column_permutation=True).match


def test_execution_errors_are_classified(ex, db):
    assert ex.execute(db, "SELEC name FROM singer").status == SQL_SYNTAX_ERROR
    assert ex.execute(db, "SELECT name FROM nope").status == UNKNOWN_TABLE
    assert ex.execute(db, "SELECT nope FROM singer").status == UNKNOWN_COLUMN


def test_timeout(db):
    e = SafeExecutor(timeout_s=0.5, max_rows=10)
    try:
        r = e.execute(db, "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT count(*) FROM c")
        assert r.status == TIMEOUT
    finally:
        e.close()


def test_read_only_and_unsafe_rejected(ex, db):
    for sql in ["DROP TABLE singer", "DELETE FROM singer", "INSERT INTO singer(id) VALUES (9)",
                "ATTACH DATABASE 'x.db' AS x", "PRAGMA writable_schema=1", "SELECT 1; DROP TABLE singer"]:
        assert ex.execute(db, sql).status != SUCCESS
    assert ex.execute(db, "DROP TABLE singer").status == UNSAFE_QUERY
    assert ex.execute(db, "SELECT count(*) FROM singer").rows == [(4,)]  # data intact


def test_turkish_text_is_compared_exactly(ex, db):
    # stored 'İSTANBUL' vs predicted literal 'istanbul' must NOT match (no case folding in the comparator)
    gold = "SELECT şehir_id FROM şehir WHERE ad = 'İSTANBUL'"
    assert match(ex, db, gold, gold)[0]
    ok, reason = match(ex, db, gold, "SELECT şehir_id FROM şehir WHERE ad = 'istanbul'")
    assert not ok
    # SQLite LOWER() does not fold İ/I the Turkish way -> documented database-specific failure mode
    r = ex.execute(db, "SELECT lower(ad) FROM şehir WHERE şehir_id = 3")
    assert r.rows == [("iĞdir",)]
    assert compare_results([("Ayşe",)], [("Ayse",)], False).match is False


def test_sql_extraction_from_markdown_and_thinking():
    assert extract_sql("```sql\nSELECT 1\n```").sql == "SELECT 1"
    assert extract_sql("Here it is:\n```sqlite\nSELECT a FROM t;\n```\nDone.").sql == "SELECT a FROM t"
    assert extract_sql("<think>reasoning SELECT x</think>SELECT name FROM singer;").sql == "SELECT name FROM singer"
    assert extract_sql("SQL: SELECT name FROM singer WHERE ad = 'a;b'").sql == "SELECT name FROM singer WHERE ad = 'a;b'"
    assert extract_sql("I cannot answer.").sql is None
    assert extract_sql("").status == "empty_output"
    e = extract_sql("SELECT 1; SELECT 2")
    assert e.sql == "SELECT 1" and "multiple_statements_first_kept" in e.flags


def test_prompt_never_contains_gold_sql(db):
    rec = {"id": "q1", "db_id": "t", "question_en": "How many singers are there?",
           "gold_sql": "SELECT count(*) FROM singer WHERE age > 20", "authoring_metadata": {}}
    b = PromptBuilder({"method": "zero_shot", "few_shot_k": 0, "schema_format": "ddl"}, lambda _: db)
    p = b.build(rec, "en")
    assert "count(*) FROM singer WHERE" not in p.text
    assert "How many singers are there?" in p.text
    with pytest.raises(LeakageError):
        check_leakage("... " + rec["gold_sql"] + " ...", rec)


def test_leakage_guard_allows_table_names_but_not_hint_fields():
    rec = {"id": "tr_x", "gold_sql": "SELECT SUM(başvuru_sayısı) FROM askıda_fatura_başvuru",
           "authoring_metadata": {"plan_tablolar": "askıda_fatura_başvuru",
                                  "plan_hedef": "Toplam başvuru sayısını sor, tuzak yok.",
                                  "plan_ipucu_sql": "SELECT SUM(başvuru_sayısı) FROM askıda_fatura_başvuru"}}
    check_leakage("CREATE TABLE askıda_fatura_başvuru (başvuru_sayısı INTEGER)\nSoru: ...", rec)  # schema only: OK
    with pytest.raises(LeakageError):
        check_leakage("İpucu: Toplam başvuru sayısını sor, tuzak yok.", rec)

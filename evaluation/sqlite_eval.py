"""Pilot single-database execution comparison, not the official Spider Test Suite Accuracy.
For trustworthy scores use the official Spider evaluator for Spider, and inspect native cases.
Only SELECT / WITH statements are allowed, executed read-only with timeout via SQLite progress handler.
"""
import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path


def execute(db: Path, sql: str):
    sql = sql.strip()
    if not sql.lower().startswith(('select ', 'with ', 'select\n', 'with\n')):
        raise ValueError('Only SELECT/WITH queries allowed')
    uri = db.resolve().as_uri() + '?mode=ro'
    con = sqlite3.connect(uri, uri=True)
    con.execute('PRAGMA query_only=ON')
    steps = 0
    def progress():
        nonlocal steps
        steps += 1
        return 1 if steps > 5000 else 0
    con.set_progress_handler(progress, 1000)
    try:
        rows = con.execute(sql).fetchall()
        if len(rows) > 100000:
            raise ValueError('Result too large')
        return rows
    finally:
        con.close()


def compare(db: Path, gold_sql: str, predicted_sql: str, ordered: bool = False):
    gold = execute(db, gold_sql)
    predicted = execute(db, predicted_sql)
    # Row order matters only when manually marked as order-sensitive.
    equal = gold == predicted if ordered else Counter(gold) == Counter(predicted)
    return {'correct': equal, 'gold_rows': len(gold), 'predicted_rows': len(predicted)}

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--db', type=Path, required=True)
    p.add_argument('--gold', required=True)
    p.add_argument('--pred', required=True)
    p.add_argument('--ordered', action='store_true')
    a = p.parse_args()
    print(json.dumps(compare(a.db, a.gold, a.pred, a.ordered), ensure_ascii=False, indent=2))

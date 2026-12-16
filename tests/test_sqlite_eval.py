import sqlite3
from evaluation.sqlite_eval import compare

def test_equal_query(tmp_path):
    db = tmp_path / 'demo.sqlite'
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE students(id INTEGER PRIMARY KEY, age INTEGER)')
        con.executemany('INSERT INTO students VALUES (?, ?)', [(1, 20), (2, 22), (3, 23)])
    assert compare(db, 'SELECT COUNT(*) FROM students', 'SELECT COUNT(id) FROM students')['correct']
    assert not compare(db, 'SELECT COUNT(*) FROM students', 'SELECT COUNT(*) FROM students WHERE age > 20')['correct']

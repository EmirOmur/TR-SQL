"""Prompt text. The core instruction is identical across models and languages.

Only the QUESTION changes between the English and Turkish Spider conditions; instruction
language stays English unless instruction language is studied as a separate experiment.
"""

BASE_INSTRUCTIONS = """You are an expert in SQLite and relational databases.

Given a database schema and a natural language question, generate a valid SQLite query that answers the question.

Use only the provided tables and columns.
Preserve original database identifiers.
Return only the SQL query.
Do not include explanations."""

COLLATION_INSTRUCTIONS = """The database may contain Turkish text values.

SQLite's default LOWER(), UPPER(), LIKE, and NOCASE behavior does not provide full Turkish-aware Unicode case handling: they only fold ASCII letters A-Z.

Turkish dotted and dotless I are distinct:
I -> ı
İ -> i

Preserve Turkish characters in database identifiers and string literals.
Use stored database values when they are available.
Do not assume that Turkish and ASCII characters are interchangeable.
Generate SQL compatible with the actual database engine and its available functions."""

NORMALIZATION_INSTRUCTIONS = """Some table and column names contain Turkish characters. For each such identifier an ASCII "normalized alias" is listed to help you recognise it.
The aliases are NOT valid identifiers in the database: always write the ORIGINAL identifier in your SQL."""

FEW_SHOT_HEADER = "Here are some examples of questions and SQL queries on other databases:"

TEMPLATE_VERSION = "v1"


def render_example(ex_schema: str, question: str, sql: str, n: int) -> str:
    return f"EXAMPLE {n}\nDATABASE SCHEMA:\n{ex_schema}\n\nQUESTION:\n{question}\n\nSQL:\n{sql}"

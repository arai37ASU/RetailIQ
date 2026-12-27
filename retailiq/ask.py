"""Ask the retail data a question: python -m retailiq.ask "which stores run out most?"

Without a language model it answers the questions in questions.py. With
--model llama3.2 and Ollama running on this computer, a model writes the SQL for any
question. Nothing leaves the computer and there is no paid service.

Either way sql_guard.py checks the SQL first, the SQL is shown, and the answer is
the rows the database returned. The model never writes the answer itself, so it
can't make up a number. It can still write SQL that answers a different question,
which is why the SQL is always shown.
"""

import argparse
import json
import re
import sys
import threading
import urllib.error
import urllib.request

import duckdb
import pandas as pd

from retailiq import config, questions, sql_guard

OLLAMA_URL = "http://localhost:11434/api/generate"
QUERY_SECONDS = 10

PROMPT = """You write DuckDB SQL for a retail database.

Tables:
{tables}

Notes:
- Shelf availability = sum(on_shelf_observations) * 1.0 / sum(observations)
- rpt_stockouts has one row per stockout, so count(*) is the number of stockouts
- record_check = 'empty shelf, stock on record' means the system shows stock but the shelf is empty

Reply with one SELECT statement and nothing else. Use only these tables and columns.

Question: {question}
SQL:"""


def connect() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    conn.execute(f"set search_path = '{sql_guard.SCHEMA}'")
    conn.execute("set enable_external_access = false")  # no files, no network
    conn.execute("set lock_configuration = true")  # and no turning that back on
    return conn


def run(conn: duckdb.DuckDBPyConnection, sql: str) -> tuple[str, pd.DataFrame]:
    """Check the query, run it with a time limit, and return it with its rows."""
    safe_sql = sql_guard.check(sql)
    timer = threading.Timer(QUERY_SECONDS, conn.interrupt)
    timer.start()
    try:
        return safe_sql, conn.execute(safe_sql).df()
    finally:
        timer.cancel()


def describe_tables(conn: duckdb.DuckDBPyConnection) -> str:
    columns = conn.execute(
        "select table_name, string_agg(column_name || ' ' || data_type, ', ' order by ordinal_position)"
        " from information_schema.columns where table_schema = ? group by table_name order by 1",
        [sql_guard.SCHEMA]).fetchall()
    return "\n".join(f"{table}({names})" for table, names in columns)


def write_sql(conn: duckdb.DuckDBPyConnection, question: str, model: str) -> str:
    body = json.dumps({
        "model": model, "stream": False, "options": {"temperature": 0, "seed": 1},
        "prompt": PROMPT.format(tables=describe_tables(conn), question=question),
    }).encode()
    request = urllib.request.Request(OLLAMA_URL, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        text = json.load(response)["response"]
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", text, re.DOTALL)
    return (fenced.group(1) if fenced else text).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask the retail data a question.")
    parser.add_argument("question", nargs="+")
    parser.add_argument("--model", help="an Ollama model that writes SQL, for example llama3.2")
    args = parser.parse_args()
    text = " ".join(args.question)

    with connect() as conn:
        known = None if args.model else questions.find(text)
        if known is None and not args.model:
            print("I can answer these without a language model:")
            print("\n".join(f"  - {q.example}" for q in questions.QUESTIONS))
            print("For anything else, install Ollama and add --model llama3.2")
            return 1
        try:
            sql, rows = run(conn, known.sql if known else write_sql(conn, text, args.model))
        except sql_guard.UnsafeQuery as exc:
            print(f"Refused to run the generated SQL: {exc}")
            return 1
        except duckdb.Error as exc:
            print(f"The generated SQL failed: {str(exc).splitlines()[0]}")
            return 1
        except urllib.error.URLError as exc:
            print(f"Could not reach Ollama at {OLLAMA_URL}: {exc.reason}")
            return 1

    print(f"SQL: {' '.join(sql.split())}\n")
    print(rows.to_string(index=False, max_rows=20) if len(rows) else "No rows.")
    if known and len(rows):
        print("\n" + known.answer.format(**rows.iloc[0].to_dict()))
    elif args.model:
        print("\nA model wrote this SQL. Check that it matches your question.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

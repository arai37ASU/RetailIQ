"""Decide whether a SQL query is safe to run on the retail warehouse.

A query passes only if it is a single SELECT that reads the reporting tables. This
is an allowlist: anything not recognized is refused. The database connection in
ask.py is a second, independent barrier. It is read-only and can't open files.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

SCHEMA = "analytics_reporting"
ALLOWED_TABLES = {
    "rpt_operations_daily", "rpt_store_product_daily", "rpt_stockouts",
    "rpt_attention", "rpt_data_quality_daily",
}
# Functions sqlglot doesn't know are refused unless they are listed here.
ALLOWED_UNKNOWN_FUNCTIONS = {"dayname", "monthname"}
MAX_ROWS = 200


class UnsafeQuery(ValueError):
    pass


def check(sql: str) -> str:
    """Return the query to run, with a row limit, or raise UnsafeQuery."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except SqlglotError as exc:
        raise UnsafeQuery(f"not valid SQL: {str(exc).splitlines()[0]}") from exc
    if len(statements) != 1:
        raise UnsafeQuery("exactly one statement is allowed")

    query = statements[0]
    if not isinstance(query, exp.Query):
        raise UnsafeQuery("only SELECT is allowed")
    if query.find(exp.DML, exp.DDL, exp.Command, exp.Into, exp.Lock) not in (None, query):
        raise UnsafeQuery("only reading is allowed")

    temporary = {cte.alias_or_name.lower() for cte in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        name = table.name.lower()
        if not isinstance(table.this, exp.Identifier):
            raise UnsafeQuery("table functions are not allowed")
        if table.catalog or table.db.lower() not in ("", SCHEMA):
            raise UnsafeQuery(f"{table.sql()} is outside the reporting tables")
        if name not in ALLOWED_TABLES and not (name in temporary and not table.db):
            raise UnsafeQuery(f"{name} is not a reporting table")
    if not query.find(exp.Table):
        raise UnsafeQuery("the query reads no reporting table")

    for function in query.find_all(exp.Anonymous):
        if function.name.lower() not in ALLOWED_UNKNOWN_FUNCTIONS:
            raise UnsafeQuery(f"function {function.name} is not allowed")
    for function in query.find_all(exp.Func):
        if function.sql_name().lower().startswith("read_"):
            raise UnsafeQuery("reading files is not allowed")

    limit = query.args.get("limit")
    if limit is None or not isinstance(limit.expression, exp.Literal) \
            or int(limit.expression.this) > MAX_ROWS:
        query = query.limit(MAX_ROWS)
    return query.sql(dialect="duckdb")

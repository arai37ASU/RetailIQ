"""Queries the guard must refuse, and ones it must let through."""

import pytest

from retailiq.sql_guard import MAX_ROWS, UnsafeQuery, check


@pytest.mark.parametrize("sql", [
    "drop table rpt_stockouts",
    "delete from rpt_stockouts",
    "update rpt_stockouts set cause = 'x'",
    "insert into rpt_stockouts select * from rpt_stockouts",
    "create table copy as select * from rpt_stockouts",
    "select * from rpt_stockouts; drop table rpt_stockouts",
    "attach 'other.db'",
    "copy rpt_stockouts to 'out.csv'",
    "copy (select * from rpt_stockouts) to 'out.csv'",
    "pragma database_list",
    "set enable_external_access = true",
    "install httpfs",
    "select * from read_csv('/etc/passwd')",
    "select * from read_text('/etc/passwd')",
    "select * from '/etc/passwd'",
    "select * from raw.sales",
    "select * from analytics_marts.fct_sales",
    "select * from information_schema.tables",
    "select * from duckdb_settings()",
    "select getenv('HOME') from rpt_stockouts",
    "select (select content from read_text('/etc/passwd')) from rpt_stockouts",
    "with x as (select * from raw.sales) select * from x",
    "with raw_sales as (delete from rpt_stockouts returning *) select * from raw_sales",
    "select 1",
    "",
    "this is not sql",
])
def test_refuses(sql):
    with pytest.raises(UnsafeQuery):
        check(sql)


@pytest.mark.parametrize("sql", [
    "select store_name, count(*) from rpt_stockouts group by store_name",
    "select * from analytics_reporting.rpt_attention order by attention_rank limit 5",
    "with s as (select * from rpt_stockouts) select cause, median(hours_out) from s group by cause",
    "select store_name from rpt_attention union select store_name from rpt_stockouts",
    "select 'drop table x' as words from rpt_attention",
])
def test_allows(sql):
    assert check(sql)


def test_adds_or_lowers_the_row_limit():
    assert check("select * from rpt_stockouts").endswith(f"LIMIT {MAX_ROWS}")
    assert check("select * from rpt_stockouts limit 99999").endswith(f"LIMIT {MAX_ROWS}")
    assert check("select * from rpt_stockouts limit 5").endswith("LIMIT 5")

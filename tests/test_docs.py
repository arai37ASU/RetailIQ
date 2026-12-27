"""The data dictionary must mention every column of the marts and reporting tables."""

import re

import duckdb
import pytest

from retailiq import config

DICTIONARY = config.ROOT / "docs" / "data-dictionary.md"


@pytest.mark.skipif(not (config.DUCKDB_PATH.exists() and DICTIONARY.exists()),
                    reason="needs a built warehouse: ./run_pipeline.sh")
def test_every_warehouse_column_is_in_the_data_dictionary():
    words = set(re.findall(r"\w+", DICTIONARY.read_text()))
    with duckdb.connect(str(config.DUCKDB_PATH), read_only=True) as conn:
        columns = conn.execute("""
            select table_name, column_name from information_schema.columns
            where table_schema in ('analytics_marts', 'analytics_reporting')""").fetchall()
    assert columns
    assert [c for c in columns if not set(c) <= words] == []

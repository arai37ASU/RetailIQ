"""Make a bigger set of raw files by copying the stores: python -m benchmarks.make_data 10

Each copy gets its own store, sale and scan numbers, so nothing looks like a duplicate
that wasn't one before. The share of damaged rows stays the same. Products, categories
and dates are shared. The result goes to data/bench/<copies>x/raw.
"""

import sys

import duckdb

from retailiq import config
from retailiq.spark.tables import TABLES

SHARED = ("products", "categories")
SHIFT = {"store_id": 10, "transaction_id": 10_000_000, "sale_line_id": 10_000_000,
         "scan_id": 10_000_000, "observation_id": 10_000_000, "stockout_id": 10_000_000,
         "restock_id": 10_000_000}


def main(copies: int) -> None:
    folder = config.DATA_DIR / "bench" / f"{copies}x" / "raw"
    folder.mkdir(parents=True, exist_ok=True)
    total = 0
    with duckdb.connect() as conn:
        conn.execute("set preserve_insertion_order = true")
        for name, table in TABLES.items():
            source = f"read_csv('{config.RAW_DIR / name}.csv', all_varchar = true)"
            number = 1 if name in SHARED else copies
            # stockout_id is exported as 22.0 in one file, so it goes through a decimal.
            shown = ", ".join(
                f"cast(cast({column} as double) as bigint) + copy * {SHIFT[column]} as {column}"
                if column in SHIFT else column for column in table.columns)
            target = folder / f"{name}.csv"
            conn.execute(f"copy (select {shown} from range({number}) as copies(copy), {source}) "
                         f"to '{target}' (header, delimiter ',')")
            total += target.stat().st_size
    print(f"{copies}x: {total / 1e6:.0f} MB in {folder}")


if __name__ == "__main__":
    main(int(sys.argv[1]))

"""Write the synthetic raw files: python -m retailiq.generate [--days 90] [--seed 42]

The simulation gives clean tables. This step then damages them the way real exports
get damaged, and records exactly how many rows it touched in
data/raw/planted_issues.json. Tests compare the cleaning step against that record.
"""

import argparse
import json
from datetime import datetime

import numpy as np
import pandas as pd

from retailiq import config
from retailiq.catalog import STORES
from retailiq.simulate import simulate

START = datetime(2026, 9, 1)
TIME_COLUMNS = {
    "sales": ["sold_at"],
    "robot_scans": ["started_at", "finished_at"],
    "shelf_observations": ["observed_at"],
    "stockouts": ["started_at", "resolved_at"],
    "restocks": ["requested_at", "completed_at"],
}


def format_times(times: pd.Series, style: str) -> pd.Series:
    if style == "utc":
        utc = times.dt.tz_localize(config.STORE_TIMEZONE).dt.tz_convert("UTC")
        return utc.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if style == "us_format":
        return times.dt.strftime("%m/%d/%Y %I:%M:%S %p")
    return times.dt.strftime("%Y-%m-%d %H:%M:%S")


def write_times_as_each_store_does(table: pd.DataFrame, column: str) -> pd.Series:
    """Stores 5 and 7 export times differently from the rest (see catalog.STORES)."""
    text = pd.Series(index=table.index, dtype=object)
    for store_id, *_, style in STORES:
        rows = table["store_id"] == store_id
        text[rows] = format_times(table.loc[rows, column], style)
    return text


def damage(tables: dict[str, pd.DataFrame], seed: int) -> tuple[dict, dict]:
    rng = np.random.default_rng(seed + 100)
    tables = {name: table.copy() for name, table in tables.items()}
    planted = {}
    untouched = {name: np.ones(len(table), dtype=bool) for name, table in tables.items()}

    def pick(name: str, issue: str, share: float, allowed=None) -> pd.Index:
        """Choose rows for one issue. No row gets two, so the counts stay exact."""
        candidates = untouched[name] if allowed is None else untouched[name] & allowed.to_numpy()
        rows = rng.choice(np.nonzero(candidates)[0], round(share * len(tables[name])), replace=False)
        untouched[name][rows] = False
        planted.setdefault(name, {})[issue] = len(rows)
        return tables[name].index[rows]

    for name, columns in TIME_COLUMNS.items():
        for column in columns:
            tables[name][column] = write_times_as_each_store_does(tables[name], column)

    sales = tables["sales"]
    sales.loc[pick("sales", "missing_price", 0.003), "unit_price"] = np.nan
    sales.loc[pick("sales", "unknown_product", 0.001), "product_id"] = 9999
    sales.loc[pick("sales", "invalid_quantity", 0.001), "quantity"] = 0
    sales.loc[pick("sales", "invalid_timestamp", 0.0005), "sold_at"] = "0000-00-00 00:00:00"

    inventory = tables["inventory"]
    inventory["recorded_on_hand"] = inventory["recorded_on_hand"].astype("Float64")
    negative = pick("inventory", "negative_quantity", 0.004)
    inventory.loc[negative, "recorded_on_hand"] = -1 - inventory.loc[negative, "recorded_on_hand"]
    inventory.loc[pick("inventory", "missing_quantity", 0.005), "recorded_on_hand"] = pd.NA

    seen = tables["shelf_observations"]
    seen["observed_units"] = seen["observed_units"].astype("Float64")
    seen.loc[pick("shelf_observations", "missing_quantity", 0.006), "observed_units"] = pd.NA
    future = pick("shelf_observations", "future_timestamp", 0.0005)
    seen.loc[future, "observed_at"] = "2062-01-01 10:00:00"

    refills = tables["restocks"]
    backwards = pick("restocks", "completed_before_requested", 0.01)
    refills.loc[backwards, ["requested_at", "completed_at"]] = (
        refills.loc[backwards, ["completed_at", "requested_at"]].to_numpy())

    categories = tables["categories"]
    categories["category_name"] = ["dairy", "Bakery ", "BEVERAGES", "Snacks", " pantry",
                                   "Frozen", "household", "Personal care"]

    # Whole rows sent twice, as happens when an export is retried.
    for name, share in [("sales", 0.005), ("inventory", 0.003), ("shelf_observations", 0.004)]:
        repeats = tables[name].loc[pick(name, "duplicate", share)]
        tables[name] = pd.concat([tables[name], repeats]).sample(frac=1, random_state=seed)
    return tables, planted


def main():
    parser = argparse.ArgumentParser(description="Write synthetic retail files.")
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    tables, true_lost_units = simulate(START, args.days, args.seed)
    tables, planted = damage(tables, args.seed)
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(config.RAW_DIR / f"{name}.csv", index=False)
        print(f"{name}: {len(table):,} rows")
    record = {"days": args.days, "seed": args.seed, "issues": planted,
              "true_lost_units": true_lost_units}
    (config.RAW_DIR / "planted_issues.json").write_text(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()

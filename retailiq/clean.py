"""Clean the raw files: python -m retailiq.clean

Every incoming row ends in exactly one place:
  accepted  data/clean/<table>.parquet, with quality_issue set if a value was repaired
  rejected  data/clean/rejected_rows.parquet, with the reason and the original row
Nothing is dropped silently, so received = accepted + rejected always holds.

Python does the row-level work: parsing, duplicates, impossible values. Business
meaning (what counts as a stockout, how availability is measured) is left to dbt.
"""

import json
import sys

import pandas as pd

from retailiq import config

REJECTED_COLUMNS = ["source_table", "reason", "store_id", "event_date", "original_row"]
KEYS = {
    "stores": ["store_id"],
    "categories": ["category_id"],
    "products": ["product_id"],
    "sales": ["sale_line_id"],
    "inventory": ["snapshot_date", "store_id", "product_id"],
    "robot_scans": ["scan_id"],
    "shelf_observations": ["observation_id"],
    "stockouts": ["stockout_id"],
    "restocks": ["restock_id"],
}
# The column that says when a row happened, used to report quality by day.
EVENT_TIME = {
    "sales": "sold_at", "inventory": "snapshot_date", "robot_scans": "started_at",
    "shelf_observations": "observed_at", "stockouts": "started_at", "restocks": "requested_at",
}


def parse_times(text: pd.Series) -> pd.Series:
    """Turn the three formats the stores send into local Arizona time.

    Anything unreadable becomes NaT, which the caller rejects.
    """
    text = text.astype("string")
    local = pd.to_datetime(text, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    us_style = pd.to_datetime(text, format="%m/%d/%Y %I:%M:%S %p", errors="coerce")
    utc = pd.to_datetime(text, format="%Y-%m-%dT%H:%M:%SZ", errors="coerce", utc=True)
    utc_as_local = utc.dt.tz_convert(config.STORE_TIMEZONE).dt.tz_localize(None)
    return local.fillna(us_style).fillna(utc_as_local)


class Cleaner:
    """Applies checks to one table and keeps every row it rejects."""

    def __init__(self, name: str, table: pd.DataFrame):
        self.name = name
        self.original = table.reset_index(drop=True)
        self.table = self.original.copy()
        self.rejected = []
        self.received = len(table)

    def reject(self, bad: pd.Series, reason: str):
        rows = self.table[bad.fillna(False).astype(bool)]
        if rows.empty:
            return
        event = EVENT_TIME.get(self.name)
        when = pd.to_datetime(rows[event], errors="coerce") if event else pd.NaT
        self.rejected.append(pd.DataFrame({
            "source_table": self.name,
            "reason": reason,
            "store_id": rows["store_id"] if "store_id" in rows else pd.NA,
            "event_date": when.dt.date if event else pd.NaT,
            "original_row": [json.dumps(row, default=str)
                             for row in self.original.loc[rows.index].to_dict("records")],
        }))
        self.table = self.table.drop(rows.index)

    def reject_duplicates(self):
        self.reject(self.table.duplicated(KEYS[self.name]), "duplicate")


def clean_all(raw: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    cleaners = {name: Cleaner(name, table) for name, table in raw.items()}
    for cleaner in cleaners.values():
        cleaner.table["quality_issue"] = pd.Series(pd.NA, index=cleaner.table.index, dtype="string")

    categories = cleaners["categories"].table
    categories["category_name"] = categories["category_name"].str.strip().str.title()

    # Times first: duplicates and rejects are reported by day.
    for name, columns in {"sales": ["sold_at"], "robot_scans": ["started_at", "finished_at"],
                          "shelf_observations": ["observed_at"],
                          "stockouts": ["started_at", "resolved_at"],
                          "restocks": ["requested_at", "completed_at"]}.items():
        for column in columns:
            cleaners[name].table[column] = parse_times(cleaners[name].table[column])
    inventory = cleaners["inventory"].table
    inventory["snapshot_date"] = pd.to_datetime(inventory["snapshot_date"], errors="coerce")

    for cleaner in cleaners.values():
        cleaner.reject_duplicates()

    products = cleaners["products"].table
    last_day = cleaners["inventory"].table["snapshot_date"].max() + pd.Timedelta(days=1)

    sales = cleaners["sales"]
    sales.reject(sales.table["sold_at"].isna(), "invalid_timestamp")
    sales.reject(~sales.table["product_id"].isin(products["product_id"]), "unknown_product")
    sales.reject(~(sales.table["quantity"] > 0), "invalid_quantity")
    no_price = sales.table["unit_price"].isna()
    list_price = sales.table["product_id"].map(products.set_index("product_id")["list_price"])
    sales.table["unit_price"] = sales.table["unit_price"].fillna(list_price)
    sales.table.loc[no_price, "quality_issue"] = "missing_price"

    stock = cleaners["inventory"]
    stock.reject(stock.table["recorded_on_hand"].isna(), "missing_quantity")
    stock.reject(stock.table["recorded_on_hand"] < 0, "negative_quantity")

    seen = cleaners["shelf_observations"]
    seen.reject(seen.table["observed_at"].isna(), "invalid_timestamp")
    seen.reject(seen.table["observed_at"] >= last_day, "future_timestamp")
    seen.reject(seen.table["observed_units"].isna(), "missing_quantity")

    refills = cleaners["restocks"]
    refills.reject(refills.table["completed_at"] < refills.table["requested_at"],
                   "completed_before_requested")

    for name, columns in {"sales": ["quantity"], "inventory": ["recorded_on_hand"],
                          "shelf_observations": ["observed_units"]}.items():
        for column in columns:
            cleaners[name].table[column] = cleaners[name].table[column].astype("int64")

    pieces = [piece for cleaner in cleaners.values() for piece in cleaner.rejected]
    rejected = (pd.concat(pieces, ignore_index=True) if pieces
                else pd.DataFrame(columns=REJECTED_COLUMNS))
    # A row with an unusable date can't be placed on a day.
    dates = pd.to_datetime(rejected["event_date"], errors="coerce")
    rejected["event_date"] = dates.where(dates < last_day)

    accepted = {name: cleaner.table.reset_index(drop=True) for name, cleaner in cleaners.items()}
    for name, cleaner in cleaners.items():
        lost = cleaner.received - len(accepted[name]) - (rejected["source_table"] == name).sum()
        if lost:
            raise RuntimeError(f"{name}: {lost} row(s) neither accepted nor rejected")
    return accepted, rejected


def main() -> int:
    raw = {name: pd.read_csv(config.RAW_DIR / f"{name}.csv") for name in KEYS}
    accepted, rejected = clean_all(raw)
    config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    for name, table in accepted.items():
        table.to_parquet(config.CLEAN_DIR / f"{name}.parquet", index=False)
        repaired = table["quality_issue"].notna().sum()
        print(f"{name}: received {len(raw[name]):,}, accepted {len(table):,} "
              f"({repaired:,} repaired), rejected {len(raw[name]) - len(table):,}")
    rejected.to_parquet(config.CLEAN_DIR / "rejected_rows.parquet", index=False)

    # Row counts taken here let dbt check that nothing went missing later.
    audit = pd.DataFrame([{"source_table": name, "rows_received": len(raw[name]),
                           "rows_accepted": len(accepted[name])} for name in KEYS])
    audit.to_parquet(config.CLEAN_DIR / "load_audit.parquet", index=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())

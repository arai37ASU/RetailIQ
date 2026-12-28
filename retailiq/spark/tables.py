"""What each table looks like and which rows are refused.

These are the rules of retailiq/clean.py written for Spark. tests/spark compares the
two row by row, so a rule changed in one place only is caught.
"""

from dataclasses import dataclass, field

from retailiq.clean import EVENT_TIME, KEYS

TIME, DAY, WHOLE, DECIMAL, TEXT = "time", "day", "whole", "decimal", "text"


@dataclass(frozen=True)
class Table:
    name: str
    columns: dict[str, str]
    # (reason, SQL condition). The first one that is true wins, as in the pandas version.
    rules: list[tuple[str, str]] = field(default_factory=list)

    @property
    def key(self) -> list[str]:
        return KEYS[self.name]

    @property
    def event_time(self) -> str | None:
        return EVENT_TIME.get(self.name)


TABLES = {table.name: table for table in [
    Table("stores", {"store_id": WHOLE, "store_name": TEXT, "city": TEXT, "state": TEXT}),
    Table("categories", {"category_id": WHOLE, "category_name": TEXT, "supplier_lead_days": WHOLE}),
    Table("products", {"product_id": WHOLE, "sku": TEXT, "product_name": TEXT,
                       "category_id": WHOLE, "list_price": DECIMAL}),
    Table("sales", {"sale_line_id": WHOLE, "transaction_id": WHOLE, "store_id": WHOLE,
                    "product_id": WHOLE, "sold_at": TIME, "quantity": WHOLE, "unit_price": DECIMAL},
          [("invalid_timestamp", "sold_at is null"),
           ("unknown_product", "list_price is null"),
           ("invalid_quantity", "not coalesce(quantity > 0, false)")]),
    Table("inventory", {"snapshot_date": DAY, "store_id": WHOLE, "product_id": WHOLE,
                        "recorded_on_hand": WHOLE},
          [("missing_quantity", "recorded_on_hand is null"),
           ("negative_quantity", "recorded_on_hand < 0")]),
    Table("robot_scans", {"scan_id": WHOLE, "store_id": WHOLE, "started_at": TIME,
                          "finished_at": TIME, "scan_status": TEXT}),
    Table("shelf_observations", {"observation_id": WHOLE, "scan_id": WHOLE, "store_id": WHOLE,
                                 "product_id": WHOLE, "observed_at": TIME, "observed_units": WHOLE,
                                 "shelf_capacity": WHOLE, "confidence": DECIMAL},
          [("invalid_timestamp", "observed_at is null"),
           ("future_timestamp", "observed_at >= last_day"),
           ("missing_quantity", "observed_units is null")]),
    Table("stockouts", {"stockout_id": WHOLE, "store_id": WHOLE, "product_id": WHOLE,
                        "started_at": TIME, "resolved_at": TIME, "cause": TEXT}),
    Table("restocks", {"restock_id": WHOLE, "store_id": WHOLE, "product_id": WHOLE,
                       "stockout_id": WHOLE, "requested_at": TIME, "completed_at": TIME,
                       "units_restocked": WHOLE, "requested_by": TEXT},
          [("completed_before_requested", "completed_at < requested_at")]),
]}

# Big enough to be worth splitting into one folder per month.
PARTITIONED = ["sales", "inventory", "shelf_observations"]

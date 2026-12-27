"""Build tableau/RetailIQ.twbx with five dashboards: python tableau/build_workbook.py

Run the pipeline first, and `pip install -r requirements-tableau.txt`. To change a dashboard for good, change it here; edits made
in Tableau are lost the next time this runs, so save those under another name.
"""

import sys
from pathlib import Path

import duckdb
from tableauhyperapi import (Connection, CreateMode, HyperProcess, Inserter, SqlType,
                             TableDefinition, TableName, Telemetry)
from workbook import Workbook

FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER.parent))

from retailiq import config, export  # noqa: E402

HYPER = config.DATA_DIR / "tableau" / "retailiq.hyper"
# DuckDB type: (type in the Hyper file, type in the workbook). Anything else is a whole number.
TYPES = {"VARCHAR": (SqlType.text, "string"), "BOOLEAN": (SqlType.bool, "boolean"),
         "DATE": (SqlType.date, "date"), "TIMESTAMP": (SqlType.timestamp, "datetime"),
         "DOUBLE": (SqlType.double, "real")}
WHOLE_NUMBER = (SqlType.big_int, "integer")

PERCENT, DOLLARS, WHOLE = "p0.0%", 'c"$"#,##0', "n#,##0"
AVAILABILITY = "SUM([on_shelf_observations]) / SUM([observations])"
CAUSES = {"shelf_not_refilled": "#2f6690", "no_stock_in_store": "#d97732"}
MAIN_CAUSES = {"refilling: stock was in the back room": "#2f6690", "ordering: store ran out": "#d97732"}
CHECKS = {"consistent": "#c5d3de", "empty shelf, stock on record": "#d97732",
          "record below shelf count": "#9a6fb0", "cannot compare": "#eceff1"}
NOTE = "Synthetic data for ten made-up stores, September to November 2026. "


def write_hyper() -> dict[str, dict[str, str]]:
    """Copy the reporting tables into a Hyper file and return each table's column types."""
    HYPER.parent.mkdir(parents=True, exist_ok=True)
    columns = {}
    with (duckdb.connect(str(config.DUCKDB_PATH), read_only=True) as source,
          HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU,
                       parameters={"log_config": ""}) as hyper,
          Connection(hyper.endpoint, str(HYPER), CreateMode.CREATE_AND_REPLACE) as target):
        for table in export.TABLES:
            types = {name: TYPES.get(kind, WHOLE_NUMBER) for name, kind, *_ in
                     source.execute(f"describe analytics_reporting.{table}").fetchall()}
            columns[table] = {name: kind for name, (_, kind) in types.items()}
            definition = TableDefinition(TableName("public", table), [
                TableDefinition.Column(name, sql_type()) for name, (sql_type, _) in types.items()])
            target.catalog.create_table(definition)
            with Inserter(target, definition) as inserter:
                inserter.add_rows(source.execute(f"select * from analytics_reporting.{table}").fetchall())
                inserter.execute()
    return columns


def numbers_row(names, y=74, height=78, width=1200):
    each = (width - 20) / len(names)
    return [(name, 10 + i * each, y, each, height) for i, name in enumerate(names)]


def build():
    columns = write_hyper()
    book = Workbook()
    money = {c: DOLLARS for c in ("revenue", "estimated_lost_revenue")}

    operations = book.add_source("rpt_operations_daily", "Operations", columns["rpt_operations_daily"], {
        "Shelf availability": AVAILABILITY,
        "Lost revenue share": "SUM([estimated_lost_revenue]) / (SUM([revenue]) + SUM([estimated_lost_revenue]))",
        "Scans completed": "SUM([completed_scans]) / SUM([scheduled_scans])",
        "Average basket": "SUM([revenue]) / SUM([transactions])",
    }, money | {"Shelf availability": PERCENT, "Lost revenue share": PERCENT, "Scans completed": PERCENT,
                "Average basket": 'c"$"#,##0.00', "stockouts_started": WHOLE})
    products = book.add_source("rpt_store_product_daily", "Stores and products",
                               columns["rpt_store_product_daily"], {
        "Shelf availability": AVAILABILITY,
        "Record mismatch": "SUM(IF [record_check] = 'empty shelf, stock on record' OR [record_check] = "
                           "'record below shelf count' THEN 1 ELSE 0 END) / "
                           "SUM(IF [record_check] <> 'cannot compare' THEN 1 ELSE 0 END)",
        "Product days": "COUNT([sku])",
    }, money | {"Shelf availability": PERCENT, "Record mismatch": PERCENT, "units_sold": WHOLE,
                "Product days": WHOLE})
    stockouts = book.add_source("rpt_stockouts", "Stockouts", columns["rpt_stockouts"], {
        "Stockouts": "COUNT([stockout_id])",
        "Reported by robot": "SUM(IF [requested_by] = 'robot' THEN 1 ELSE 0 END) / COUNT([requested_by])",
    }, money | {"Stockouts": WHOLE, "Reported by robot": PERCENT, "hours_to_refill": "n#,##0.0",
                "hours_to_report": "n#,##0.0", "open_hours_out": "n#,##0.0"})
    attention = book.add_source("rpt_attention", "Attention", columns["rpt_attention"], {}, money)
    quality = book.add_source("rpt_data_quality_daily", "Data quality", columns["rpt_data_quality_daily"], {
        "Rejected share": "SUM([rejected_rows]) / SUM([received_rows])",
    }, {"Rejected share": "p0.00%", "received_rows": WHOLE, "rejected_rows": WHOLE,
        "duplicate_rows": WHOLE, "missing_value_rows": WHOLE, "bad_time_rows": WHOLE,
        "impossible_value_rows": WHOLE, "repaired_rows": WHOLE})

    store = "none:store_name"

    def number(name, source, field):
        return book.add_sheet(name, source, mark="Text", label=field, number=True, filter_on=store)

    # 1. Operations overview
    row = [number("Revenue", operations, "sum:revenue"),
           number("Shelf availability", operations, "calc:Shelf availability"),
           number("Stockouts started", operations, "sum:stockouts_started"),
           number("Estimated lost revenue", operations, "sum:estimated_lost_revenue"),
           number("Robot scans completed", operations, "calc:Scans completed")]
    book.add_sheet("Revenue by day", operations, rows=["sum:revenue"], cols=["date:calendar_date"],
                   mark="Line", filter_on=store)
    book.add_sheet("Availability by day", operations, "Shelf availability by day",
                   rows=["calc:Shelf availability"], cols=["date:calendar_date"], mark="Line",
                   filter_on=store, axis_from_zero=False)
    book.add_sheet("Where to act first", attention,
                   "Where to act first: top 12 by estimated lost revenue",
                   rows=["none:store_name", "none:category_name"], cols=["sum:estimated_lost_revenue"],
                   color="none:main_cause", colors=MAIN_CAUSES, label="sum:estimated_lost_revenue",
                   keep=("sum:attention_rank", 1, 12), filter_on=store, hide_axis=True)
    book.add_sheet("Lost share by store", operations, "Share of possible revenue lost to empty shelves",
                   rows=[store], cols=["calc:Lost revenue share"], label="calc:Lost revenue share",
                   sort_by="calc:Lost revenue share", filter_on=store, hide_axis=True)
    book.add_dashboard("Retail operations overview", NOTE + "Lost revenue is an estimate.", [
        *numbers_row(row), ("Revenue by day", 10, 156, 590, 300), ("Availability by day", 600, 156, 590, 300),
        ("Where to act first", 10, 460, 700, 334), ("Lost share by store", 710, 460, 480, 334),
    ], ("Revenue", operations, store))

    # 2. Inventory and shelf availability
    book.add_sheet("Availability by store and category", products,
                   "Shelf availability by store and category (darker is worse)",
                   rows=[store], cols=["none:category_name"], mark="Square", color="calc:Shelf availability",
                   colors=["#b3541e", "#f6efe7"], label="calc:Shelf availability", filter_on=store)
    book.add_sheet("Least available products", products, "Ten products most often missing from the shelf",
                   rows=["none:product_name"], cols=["calc:Shelf availability"], label="calc:Shelf availability",
                   sort_by="calc:Shelf availability", descending=False, filter_on=store, hide_axis=True,
                   top=("none:product_name", 10, AVAILABILITY, "bottom"))
    book.add_sheet("Record check by store", products, "Does the stock record match the shelf? (product-days)",
                   rows=[store], cols=["calc:Product days"], color="none:record_check", colors=CHECKS,
                   filter_on=store)
    book.add_sheet("Mismatch by category", products, "Share of product-days where record and shelf disagree",
                   rows=["none:category_name"], cols=["calc:Record mismatch"], label="calc:Record mismatch",
                   sort_by="calc:Record mismatch", filter_on=store, hide_axis=True)
    book.add_dashboard("Inventory and shelf availability",
                       NOTE + "Availability = robot looks that found the product / all looks.", [
        ("Availability by store and category", 10, 74, 740, 370), ("Least available products", 750, 74, 440, 370),
        ("Record check by store", 10, 448, 740, 346), ("Mismatch by category", 750, 448, 440, 346),
    ], ("Availability by store and category", products, store))

    # 3. Store and product performance
    book.add_sheet("Revenue by store", products, rows=[store], cols=["sum:revenue"], label="sum:revenue",
                   sort_by="sum:revenue", filter_on=store, hide_axis=True)
    book.add_sheet("Revenue by category", products, rows=["none:category_name"], cols=["sum:revenue"],
                   label="sum:revenue", sort_by="sum:revenue", filter_on=store, hide_axis=True)
    book.add_sheet("Top products", products, "Ten products with the most revenue", rows=["none:product_name"],
                   cols=["sum:revenue"], label="sum:revenue", sort_by="sum:revenue", filter_on=store,
                   hide_axis=True, top=("none:product_name", 10, "SUM([revenue])", "top"))
    book.add_sheet("Revenue and availability", products, "Revenue against shelf availability, by product",
                   rows=["sum:revenue"], cols=["calc:Shelf availability"], mark="Circle",
                   detail=["none:product_name"], color="none:category_name", filter_on=store,
                   axis_from_zero=False)
    book.add_dashboard("Store and product performance", NOTE, [
        ("Revenue by store", 10, 74, 590, 340), ("Revenue by category", 600, 74, 590, 340),
        ("Top products", 10, 418, 590, 376), ("Revenue and availability", 600, 418, 590, 376),
    ], ("Revenue by store", products, store))

    # 4. Stockouts and restocking
    row = [number("Stockouts", stockouts, "calc:Stockouts"),
           number("Median hours to refill", stockouts, "median:hours_to_refill"),
           number("Median hours to report", stockouts, "median:hours_to_report"),
           number("Reported by a robot", stockouts, "calc:Reported by robot"),
           number("Estimated lost revenue (stockouts)", stockouts, "sum:estimated_lost_revenue")]
    book.add_sheet("Stockouts by day", stockouts, "Stockouts by day and cause", rows=["calc:Stockouts"],
                   cols=["date:stockout_date"], color="none:cause", colors=CAUSES, filter_on=store)
    book.add_sheet("Refill time by store", stockouts, "Median hours from report to refill (nights included)",
                   rows=[store], cols=["median:hours_to_refill"], label="median:hours_to_refill",
                   sort_by="median:hours_to_refill", filter_on=store, hide_axis=True)
    book.add_sheet("Costliest products", stockouts, "Ten products losing the most revenue (estimate)",
                   rows=["none:product_name"], cols=["sum:estimated_lost_revenue"],
                   label="sum:estimated_lost_revenue", sort_by="sum:estimated_lost_revenue", filter_on=store,
                   hide_axis=True, top=("none:product_name", 10, "SUM([estimated_lost_revenue])", "top"))
    book.add_sheet("Hours out by cause", stockouts, "Average open hours without stock, by category and cause",
                   rows=["none:category_name", "none:cause"], cols=["avg:open_hours_out"], color="none:cause",
                   colors=CAUSES, label="avg:open_hours_out", filter_on=store, hide_axis=True)
    book.add_dashboard("Stockouts and restocking", NOTE + "Lost revenue is an estimate.", [
        *numbers_row(row), ("Stockouts by day", 10, 156, 700, 300), ("Refill time by store", 710, 156, 480, 300),
        ("Costliest products", 10, 460, 590, 334), ("Hours out by cause", 600, 460, 590, 334),
    ], ("Stockouts", stockouts, store))

    # 5. Data quality
    row = [number("Rows received", quality, "sum:received_rows"),
           number("Rows rejected", quality, "sum:rejected_rows"),
           number("Rejected share", quality, "calc:Rejected share"),
           number("Prices repaired", quality, "sum:repaired_rows"),
           number("Duplicates", quality, "sum:duplicate_rows")]
    book.add_sheet("Rejected share by day", quality, rows=["calc:Rejected share"], cols=["date:calendar_date"],
                   mark="Line", filter_on=store)
    book.add_sheet("Rejected share by table", quality, "Rejected share by source table",
                   rows=["none:source_table"], cols=["calc:Rejected share"], label="calc:Rejected share",
                   sort_by="calc:Rejected share", filter_on=store, hide_axis=True)
    book.add_sheet("Problems by table", quality, "Rejected rows by kind of problem",
                   rows=["none:source_table"], cols=["sum:duplicate_rows", "sum:missing_value_rows",
                                                    "sum:bad_time_rows", "sum:impossible_value_rows"],
                   filter_on=store)
    book.add_sheet("Rejected share by store", quality, rows=[store], cols=["calc:Rejected share"],
                   label="calc:Rejected share", sort_by="calc:Rejected share", filter_on=store, hide_axis=True)
    book.add_dashboard("Data quality", NOTE + "Problems were planted on purpose to test the pipeline.", [
        *numbers_row(row), ("Rejected share by day", 10, 156, 590, 300),
        ("Rejected share by table", 600, 156, 590, 300), ("Problems by table", 10, 460, 700, 334),
        ("Rejected share by store", 710, 460, 480, 334),
    ], ("Rows received", quality, store))

    book.save(FOLDER / "RetailIQ.twbx", HYPER)
    print(f"RetailIQ.twbx: {len(book.dashboards)} dashboards, {len(book.sheets)} sheets")


if __name__ == "__main__":
    build()

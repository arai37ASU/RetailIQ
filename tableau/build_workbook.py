"""Build tableau/RetailIQ.twbx with five dashboards: python tableau/build_workbook.py

Run the pipeline first, and `pip install -r requirements-tableau.txt`. To change a dashboard for good, change it here; edits made
in Tableau are lost the next time this runs, so save those under another name.
"""

import re
import sys
from pathlib import Path

import duckdb
from tableauhyperapi import (Connection, CreateMode, HyperProcess, Inserter, SqlType,
                             TableDefinition, TableName, Telemetry)
from workbook import Theme, Workbook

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
THEME = Theme(page="#e9f0ec", card="#ffffff", header="#0f3d33", header_text="#ffffff", header_muted="#b5d3c8",
              ink="#1b2b26", muted="#5b6f68", grid="#e4ebe7", accent="#0e8a6a", faded="#c9dcd4")
BLUE, ORANGE = "#257de0", "#e8622a"  # checked for color-blind readers
CAUSES = {"Stock was in the back room": BLUE, "Store ran out": ORANGE}
MAIN_CAUSES = {"refilling: stock was in the back room": BLUE, "ordering: store ran out": ORANGE}
CHECKS = {"consistent": "#c9dcd4", "empty shelf, stock on record": ORANGE,
          "record below shelf count": "#6a4ce2", "cannot compare": "#eceff1"}
CHECK_KEY = {"Match": "#c9dcd4", "Shelf empty, system shows stock": ORANGE,
             "More on shelf than in system": "#6a4ce2", "No comparison": "#eceff1"}
LOW_TO_HIGH = ["#e8622a", "#f08c5a", "#f8c4a4", "#fdebe0"]  # the lowest availability stands out
PICKED = {"picked": THEME.accent, "other": THEME.faded}
UP_DOWN = "*\u25b2 0.0%;\u25bc 0.0%;0.0%"
POINTS = '*\u25b2 0.0" points";\u25bc 0.0" points";0.0" points"'
ALL_STORES, ALL_CATEGORIES = "All stores", "All categories"
AXIS_LOW = 0.7  # the lowest availability of any store on any day is 70.2%
NOTE = "Simulated data for 10 made-up stores, Sep to Nov 2026. "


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


def numbers_row(names, y=0, height=112, width=1200):
    each = (width - 10) / len(names)
    return [(name, 5 + i * each, y, each, height) for i, name in enumerate(names)]


def shown(column, parameter, everything):
    """Two calculated fields: is this row in the reader's choice, and should its bar stand out."""
    test = f"[Parameters].[{parameter}] = '{everything}' OR [{column}] = [Parameters].[{parameter}]"
    return {f"{parameter} is shown": ("boolean", test),
            f"{parameter} color": ("string", f"IF {test} THEN 'picked' ELSE 'other' END")}


def change(date, formula, share=False):
    """The last 30 days against the 30 before. In a formula, <x> is a column to split by date."""
    last = f"{{ FIXED : MAX([{date}]) }}"
    recent = re.sub("<(.+?)>", rf"IF [{date}] > {last} - 30 THEN [\1] END", formula)
    before = re.sub("<(.+?)>", rf"IF [{date}] <= {last} - 30 AND [{date}] > {last} - 60 THEN [\1] END", formula)
    return f"100 * (({recent}) - ({before}))" if share else f"({recent}) / ({before}) - 1"


def values(table, column):
    with duckdb.connect(str(config.DUCKDB_PATH), read_only=True) as source:
        rows = source.execute(f"select distinct {column} from analytics_reporting.{table} order by 1")
        return [value for value, in rows.fetchall()]


def lowest_availability():
    """The lowest availability of a product in a store, rounded down to the nearest 5%."""
    with duckdb.connect(str(config.DUCKDB_PATH), read_only=True) as source:
        lowest, = source.execute("""
            select min(share) from (
                select sum(on_shelf_observations) / sum(observations) as share
                from analytics_reporting.rpt_store_product_daily group by store_name, sku)""").fetchone()
    return int(lowest * 20) / 20


def most_rows(kinds):
    """The longest bar in the chart of problems, with a little room after it."""
    biggest = ", ".join(f"sum({kind})" for kind in kinds)
    with duckdb.connect(str(config.DUCKDB_PATH), read_only=True) as source:
        rows = source.execute(f"""select greatest({biggest}) from analytics_reporting.rpt_data_quality_daily
                                  group by source_table""").fetchall()
    return round(1.05 * max(count for count, in rows))


def build():
    columns = write_hyper()
    book = Workbook(THEME, "RetailIQ")
    money = {c: DOLLARS for c in ("revenue", "estimated_lost_revenue")}
    book.add_parameter("Store", [ALL_STORES, *values("rpt_operations_daily", "store_name")], ALL_STORES)
    book.add_parameter("Category", [ALL_CATEGORIES, *values("rpt_store_product_daily", "category_name")],
                       ALL_CATEGORIES)
    book.add_parameter("Measure", ["Revenue ($)", "Units sold", "Estimated lost revenue ($)", "Stockouts started"],
                       "Revenue ($)")
    book.add_parameter("Sales measure", ["Revenue ($)", "Units sold"], "Revenue ($)")
    book.renamed = {"Chosen measure": "Measure", "Chosen sales": "Sales measure"}
    by_store = shown("store_name", "Store", ALL_STORES)
    by_both = by_store | shown("category_name", "Category", ALL_CATEGORIES)

    operations = book.add_source("rpt_operations_daily", "Operations", columns["rpt_operations_daily"], {
        "Shelf availability": AVAILABILITY,
        "Lost revenue share": "SUM([estimated_lost_revenue]) / (SUM([revenue]) + SUM([estimated_lost_revenue]))",
        "Scans completed": "SUM([completed_scans]) / SUM([scheduled_scans])",
        "Average basket": "SUM([revenue]) / SUM([transactions])",
        "Chosen measure": "CASE [Parameters].[Measure] WHEN 'Revenue ($)' THEN SUM([revenue]) "
                          "WHEN 'Units sold' THEN SUM([units_sold]) "
                          "WHEN 'Stockouts started' THEN SUM([stockouts_started]) "
                          "ELSE SUM([estimated_lost_revenue]) END",
        "Revenue change": change("calendar_date", "SUM(<revenue>)"),
        "Availability change": change("calendar_date", "SUM(<on_shelf_observations>) / SUM(<observations>)", share=True),
        "Stockout change": change("calendar_date", "SUM(<stockouts_started>)"),
        "Lost revenue change": change("calendar_date", "SUM(<estimated_lost_revenue>)"),
        "Scan change": change("calendar_date", "SUM(<completed_scans>) / SUM(<scheduled_scans>)", share=True),
    } | by_store, money | {"Shelf availability": PERCENT, "Lost revenue share": PERCENT,
                           "Scans completed": PERCENT, "Average basket": 'c"$"#,##0.00',
                           "stockouts_started": WHOLE, "Chosen measure": WHOLE,
        "Revenue change": UP_DOWN, "Availability change": POINTS, "Stockout change": UP_DOWN, "Lost revenue change": UP_DOWN, "Scan change": POINTS})
    products = book.add_source("rpt_store_product_daily", "Stores and products",
                               columns["rpt_store_product_daily"], {
        "Shelf availability": AVAILABILITY,
        "Record mismatch": "SUM(IF [record_check] = 'empty shelf, stock on record' OR [record_check] = "
                           "'record below shelf count' THEN 1 ELSE 0 END) / "
                           "SUM(IF [record_check] <> 'cannot compare' THEN 1 ELSE 0 END)",
        "Missing share": f"1 - {AVAILABILITY}",
        "Product days": "COUNT([sku])",
        "Chosen sales": "IF [Parameters].[Sales measure] = 'Units sold' THEN SUM([units_sold]) "
                        "ELSE SUM([revenue]) END",
    } | by_both, money | {"Shelf availability": PERCENT, "Record mismatch": PERCENT, "Missing share": PERCENT, "units_sold": WHOLE,
                          "Product days": WHOLE, "Chosen sales": WHOLE})
    stockouts = book.add_source("rpt_stockouts", "Stockouts", columns["rpt_stockouts"], {
        "Stockouts": "COUNT([stockout_id])",
        "Reason": ("string", "IF [cause] = 'no_stock_in_store' THEN 'Store ran out' "
                             "ELSE 'Stock was in the back room' END"),
        "Minutes to report": "60 * MEDIAN([hours_to_report])",
        "Reported by robot": "SUM(IF [requested_by] = 'robot' THEN 1 ELSE 0 END) / COUNT([requested_by])",
        "Stockouts change": change("stockout_date", "COUNT(<stockout_id>)"),
        "Refill change": change("stockout_date", "MEDIAN(<hours_to_refill>)"),
        "Report change": change("stockout_date", "MEDIAN(<hours_to_report>)"),
        "Robot change": change("stockout_date", "COUNT(IF [requested_by] = 'robot' THEN <stockout_id> END) / COUNT(<requested_by>)", share=True),
        "Lost change": change("stockout_date", "SUM(<estimated_lost_revenue>)"),
    } | by_both, money | {"Stockouts": WHOLE, "Minutes to report": "n#,##0.0", "Reported by robot": PERCENT, "hours_to_refill": "n#,##0.0",
                          "hours_to_report": "n#,##0.0", "open_hours_out": "n#,##0.0",
        "Stockouts change": UP_DOWN, "Refill change": UP_DOWN, "Report change": UP_DOWN, "Robot change": POINTS, "Lost change": UP_DOWN})
    attention = book.add_source("rpt_attention", "Attention", columns["rpt_attention"], {
        "Place": ("string", "SPLIT([store_name], ' ', 3) + ', ' + [category_name]")} | by_store,
                                money | {"shelf_availability": PERCENT, "median_hours_to_refill": "n#,##0.0",
                                         "stockouts": WHOLE})
    quality = book.add_source("rpt_data_quality_daily", "Data quality", columns["rpt_data_quality_daily"], {
        "Rejected share": "SUM([rejected_rows]) / SUM([received_rows])",
        "Table": ("string", "UPPER(LEFT([source_table], 1)) + REPLACE(MID([source_table], 2), '_', ' ')"),
        "Received change": change("calendar_date", "SUM(<received_rows>)"),
        "Rejected change": change("calendar_date", "SUM(<rejected_rows>)"),
        "Rejected share change": change("calendar_date", "SUM(<rejected_rows>) / SUM(<received_rows>)", share=True),
        "Repaired change": change("calendar_date", "SUM(<repaired_rows>)"),
        "Duplicate change": change("calendar_date", "SUM(<duplicate_rows>)"),
    } | by_store, {"Rejected share": "p0.00%", "received_rows": WHOLE, "rejected_rows": WHOLE,
                   "duplicate_rows": WHOLE, "missing_value_rows": WHOLE, "bad_time_rows": WHOLE,
                   "impossible_value_rows": WHOLE, "repaired_rows": WHOLE,
        "Received change": UP_DOWN, "Rejected change": UP_DOWN, "Rejected share change": POINTS, "Repaired change": UP_DOWN, "Duplicate change": UP_DOWN})
    store, category, product = "none:store_name", "none:category_name", "none:product_name"
    picked_store = dict(color="none:Store color", colors=PICKED)
    picked_category = dict(color="none:Category color", colors=PICKED)
    STORE, CATEGORY = ["Store is shown"], ["Category is shown"]
    BOTH = STORE + CATEGORY

    def number(name, source, field, only, moved):
        return book.add_sheet(name, source, mark="Text", label=field, number=True, only=only,
                              change=f"calc:{moved}")

    def bars(name, source, title, rows, measure, **more):
        """Sorted bars with the number on each one."""
        options = dict(label=measure, sort_by=measure, hide_axis=True) | more
        return book.add_sheet(name, source, title, rows=[rows], cols=[measure], **options)

    # 1. Operations overview
    page = "Retail operations overview"
    row = [number("Revenue", operations, "sum:revenue", STORE, "Revenue change"),
           number("Shelf availability", operations, "calc:Shelf availability", STORE, "Availability change"),
           number("Stockouts started", operations, "sum:stockouts_started", STORE, "Stockout change"),
           number("Estimated lost revenue", operations, "sum:estimated_lost_revenue", STORE, "Lost revenue change"),
           number("Robot scans completed", operations, "calc:Scans completed", STORE, "Scan change")]
    book.add_sheet("Measure by day", operations, "<Measure> by day, <Store>", rows=["calc:Chosen measure"],
                   cols=["date:calendar_date"], mark="Area", only=STORE)
    book.add_sheet("Availability by day", operations, "Shelf availability by day, <Store>",
                   rows=["calc:Shelf availability"], cols=["date:calendar_date"], mark="Line",
                   only=STORE, axis_range=(["calc:Shelf availability"], AXIS_LOW, 1.0))
    book.add_sheet("Where to act first", attention, "Biggest losses by store and category (estimated)",
                   rows=["none:Place"], cols=["sum:estimated_lost_revenue"], sort_by="sum:estimated_lost_revenue",
                   color="none:main_cause", colors=MAIN_CAUSES, key=CAUSES,
                   label="sum:estimated_lost_revenue", only=STORE, hide_axis=True,
                   keep=("sum:attention_rank", 1, 12),
                   tooltip=["sum:shelf_availability", "sum:stockouts", "sum:median_hours_to_refill"])
    bars("Measure by store", operations, "<Measure> by store (click to filter)", store, "calc:Chosen measure",
         tooltip=["calc:Lost revenue share", "calc:Shelf availability"], **picked_store)
    book.add_dashboard(page, "Overview", NOTE + "Lost revenue is estimated.", [
        *numbers_row(row), ("Measure by day", 5, 112, 595, 262), ("Availability by day", 600, 112, 595, 262),
        ("Measure by store", 5, 374, 480, 322), ("Where to act first", 485, 374, 710, 322),
    ], ["Measure", "Store"])
    book.on_click(page, "Measure by store", operations, store, "Store")

    # 2. Inventory and shelf availability
    page = "Inventory and shelf availability"
    book.add_sheet("Availability by store and category", products,
                   "Shelf availability by store and category (darker is worse)",
                   rows=[store], cols=[category], mark="Square", color="calc:Shelf availability",
                   colors=(0.90, 0.98, LOW_TO_HIGH), label="calc:Shelf availability", only=BOTH)
    bars("Least available products", products, "Top 10 missing products (% of shelf checks)", product,
         "calc:Missing share", only=BOTH, tooltip=["sum:revenue"],
         top=(product, 10, f"1 - {AVAILABILITY}", "top"))
    book.add_sheet("Record check by store", products, "System stock vs. actual shelf (product-days)",
                   rows=[store], cols=["calc:Product days"], color="none:record_check", colors=CHECKS,
                   key=CHECK_KEY, only=BOTH, hide_axis=True)
    bars("Mismatch by category", products, "Stock mismatch rate by category (click to filter)", category,
         "calc:Record mismatch", only=STORE, **picked_category)
    book.add_dashboard(page, "Shelf availability",
                       NOTE + "Availability is the share of robot checks that found the product.", [
        ("Availability by store and category", 5, 0, 750, 366), ("Least available products", 755, 0, 440, 366),
        ("Record check by store", 5, 366, 750, 330), ("Mismatch by category", 755, 366, 440, 330),
    ], ["Category", "Store"])
    book.on_click(page, "Mismatch by category", products, category, "Category")

    # 3. Store and product performance
    page = "Store and product performance"
    bars("Sales by store", products, "<Sales measure> by store (click to filter)", store, "calc:Chosen sales",
         only=CATEGORY, tooltip=["calc:Shelf availability"], **picked_store)
    bars("Sales by category", products, "<Sales measure> by category (click to filter)", category,
         "calc:Chosen sales", only=STORE, tooltip=["calc:Shelf availability"], **picked_category)
    bars("Top products", products, "Top 10 products by <Sales measure>", product,
         "calc:Chosen sales", only=BOTH, tooltip=["calc:Shelf availability"],
         top=(product, 10, "IF [Parameters].[Sales measure] = 'Units sold' THEN SUM([units_sold]) "
                           "ELSE SUM([revenue]) END", "top"))
    book.add_sheet("Revenue and availability", products, "Revenue vs. shelf availability (one dot per product)",
                   rows=["sum:revenue"], cols=["calc:Shelf availability"], mark="Circle",
                   detail=[product, category], only=BOTH, tooltip=["sum:units_sold"],
                   axis_titles=True, axis_range=(["calc:Shelf availability"], lowest_availability(), 1.0))
    book.add_dashboard(page, "Stores and products", NOTE, [
        ("Sales by store", 5, 0, 595, 330), ("Sales by category", 600, 0, 595, 330),
        ("Top products", 5, 330, 595, 366), ("Revenue and availability", 600, 330, 595, 366),
    ], ["Sales measure", "Category", "Store"])
    book.on_click(page, "Sales by store", products, store, "Store")
    book.on_click(page, "Sales by category", products, category, "Category")

    # 4. Stockouts and restocking
    page = "Stockouts and restocking"
    row = [number("Stockouts", stockouts, "calc:Stockouts", BOTH, "Stockouts change"),
           number("Median hours to refill", stockouts, "median:hours_to_refill", BOTH, "Refill change"),
           number("Median minutes to report", stockouts, "calc:Minutes to report", BOTH, "Report change"),
           number("Caught by robot", stockouts, "calc:Reported by robot", BOTH, "Robot change"),
           number("Lost revenue (est.)", stockouts, "sum:estimated_lost_revenue", BOTH, "Lost change")]
    book.add_sheet("Stockouts by day", stockouts, "Stockouts by day and cause, <Store>",
                   rows=["calc:Stockouts"], cols=["date:stockout_date"], mark="Area", color="none:Reason", colors=CAUSES,
                   key=CAUSES, only=BOTH, tooltip=["sum:estimated_lost_revenue"])
    bars("Refill time by store", stockouts, "Median hours to refill (includes overnight, click to filter)",
         store, "median:hours_to_refill", only=CATEGORY, tooltip=["calc:Stockouts"], **picked_store)
    bars("Costliest products", stockouts, "Top 10 products by lost revenue (estimated)", product,
         "sum:estimated_lost_revenue", only=BOTH, tooltip=["calc:Stockouts"],
         top=(product, 10, "SUM([estimated_lost_revenue])", "top"))
    book.add_sheet("Hours out by cause", stockouts, "Avg. open hours out of stock (darker is longer)",
                   rows=[category], cols=["none:Reason"], mark="Square", color="avg:open_hours_out",
                   colors=(0, 18, LOW_TO_HIGH[::-1]), label="avg:open_hours_out", only=BOTH,
                   tooltip=["calc:Stockouts"])
    book.add_dashboard(page, "Stockouts", NOTE + "Lost revenue is estimated.", [
        *numbers_row(row), ("Stockouts by day", 5, 112, 700, 262), ("Refill time by store", 705, 112, 490, 262),
        ("Costliest products", 5, 374, 595, 322), ("Hours out by cause", 600, 374, 595, 322),
    ], ["Category", "Store"])
    book.on_click(page, "Refill time by store", stockouts, store, "Store")

    # 5. Data quality
    page = "Data quality"
    row = [number("Rows received", quality, "sum:received_rows", STORE, "Received change"),
           number("Rows rejected", quality, "sum:rejected_rows", STORE, "Rejected change"),
           number("Rejected share", quality, "calc:Rejected share", STORE, "Rejected share change"),
           number("Prices repaired", quality, "sum:repaired_rows", STORE, "Repaired change"),
           number("Duplicates", quality, "sum:duplicate_rows", STORE, "Duplicate change")]
    book.add_sheet("Rejected share by day", quality, "Rejected share by day, <Store>",
                   rows=["calc:Rejected share"], cols=["date:calendar_date"], mark="Line", only=STORE,
                   tooltip=["sum:rejected_rows"])
    bars("Rejected share by table", quality, "Rejected share by table", "none:Table",
         "calc:Rejected share", only=STORE, tooltip=["sum:rejected_rows"])
    kinds = ["duplicate_rows", "missing_value_rows", "bad_time_rows", "impossible_value_rows"]
    book.add_sheet("Problems by table", quality, "Rejected rows by table and error type",
                   rows=["none:Table"], cols=[f"sum:{kind}" for kind in kinds], only=STORE,
                   axis_titles=True, axis_range=([f"sum:{kind}" for kind in kinds], 0, most_rows(kinds)))
    bars("Rejected share by store", quality, "Rejected share by store (click to filter)", store,
         "calc:Rejected share", tooltip=["sum:rejected_rows"], **picked_store)
    book.add_dashboard(page, "Data quality", NOTE + "Errors were added on purpose to test the pipeline.", [
        *numbers_row(row), ("Rejected share by day", 5, 112, 595, 262),
        ("Rejected share by table", 600, 112, 595, 262), ("Problems by table", 5, 374, 710, 322),
        ("Rejected share by store", 715, 374, 480, 322),
    ], ["Store"])
    book.on_click(page, "Rejected share by store", quality, store, "Store")

    book.save(FOLDER / "RetailIQ.twbx", HYPER)
    print(f"RetailIQ.twbx: {len(book.dashboards)} dashboards, {len(book.sheets)} sheets")


if __name__ == "__main__":
    build()

# Data dictionary

All data is synthetic. Times are local store time in Arizona. Money is in US dollars.
`python -m pytest tests/test_docs.py` checks that this page lists every column in the
warehouse.

The `_key` columns are hashes that link facts to dimensions. `date_key` is the date as
an integer, for example 20261129.

## Dimensions

### dim_date
One row per calendar day.

| Column | Meaning |
| --- | --- |
| date_key | Date as an integer |
| calendar_date | The date |
| year_number | Year |
| month_number | Month, 1 to 12 |
| month_start | First day of the month |
| weekday_number | Monday is 1, Sunday is 7 |
| is_weekend | True on Saturday and Sunday |

### dim_store
One row per store (10).

| Column | Meaning |
| --- | --- |
| store_key | Hash of the store number |
| store_id | Store number |
| store_name | Number and city, for example Store 10 Yuma |
| city | City |
| state | State, always AZ |

### dim_product
One row per product (96).

| Column | Meaning |
| --- | --- |
| product_key | Hash of the product number |
| product_id | Product number |
| sku | Stock keeping unit |
| product_name | Name and size |
| category_name | One of eight categories |
| supplier_lead_days | Days from order to delivery |
| list_price | Normal price |

## Facts

### fct_sales
One product line in one transaction.

| Column | Meaning |
| --- | --- |
| sale_line_id | Sales line number |
| transaction_id | Transaction the line belongs to |
| store_key | Link to dim_store |
| product_key | Link to dim_product |
| date_key | Link to dim_date |
| sold_at | Time of sale |
| quantity | Units sold |
| unit_price | Price per unit |
| revenue | Quantity times unit price |
| is_price_estimated | True when the price was missing and the list price was used |

### fct_inventory_daily
One product in one store on one day: the stock record, the shelf and the sales together.

| Column | Meaning |
| --- | --- |
| inventory_daily_key | Hash of day, store and product |
| store_key | Link to dim_store |
| product_key | Link to dim_product |
| date_key | Link to dim_date |
| recorded_on_hand | Units the store's system shows after closing. Empty if the row was rejected |
| observations | Robot looks at this product that day |
| on_shelf_observations | Looks that found at least one unit |
| last_observed_units | Units on the shelf at the last look |
| units_sold | Units sold that day |
| revenue | Sales that day |
| record_check | How the record compares with the shelf: consistent, empty shelf with stock on record, record below shelf count, or cannot compare |

### fct_shelf_observations
One product in one robot scan.

| Column | Meaning |
| --- | --- |
| observation_id | Observation number |
| scan_id | Scan it belongs to |
| store_key | Link to dim_store |
| product_key | Link to dim_product |
| date_key | Link to dim_date |
| observed_at | Time of the look |
| observed_units | Units counted. The robot can be off by one |
| shelf_capacity | Units that fit on the shelf |
| confidence | How sure the robot is, 0 to 1 |
| is_on_shelf | True when at least one unit was seen |

### fct_robot_scans
One scheduled scan. There are two per store per day.

| Column | Meaning |
| --- | --- |
| scan_id | Scan number |
| store_key | Link to dim_store |
| date_key | Link to dim_date |
| started_at | Start time |
| scan_status | completed or failed |
| scan_minutes | Length of the scan |

### fct_stockouts
One stockout, from the shelf emptying to being refilled.

| Column | Meaning |
| --- | --- |
| stockout_id | Stockout number |
| store_key | Link to dim_store |
| product_key | Link to dim_product |
| date_key | Day it started |
| started_at | When the shelf became empty |
| requested_at | When a refill was requested |
| resolved_at | When the shelf was refilled |
| cause | shelf_not_refilled (stock was in the back room) or no_stock_in_store |
| requested_by | robot or staff. Empty if no accepted refill row exists |
| is_open | True if not refilled by the end of the data |
| hours_out | Hours without stock, nights included |
| open_hours_out | The same, counting opening hours only |
| hours_to_report | From empty to requested |
| hours_to_refill | From requested to refilled, nights included |
| estimated_lost_units | Open hours without stock times the usual sales rate |
| estimated_lost_revenue | Estimated lost units times list price |

### fct_restocks
One shelf refill.

| Column | Meaning |
| --- | --- |
| restock_id | Refill number |
| stockout_id | Stockout it ended. Empty when the shelf was only running low |
| store_key | Link to dim_store |
| product_key | Link to dim_product |
| date_key | Day it was requested |
| requested_at | Time of the request |
| completed_at | Time of the refill |
| requested_by | robot or staff. Empty if no accepted refill row exists |
| units_restocked | Units moved to the shelf |
| hours_to_complete | From request to refill, nights included |

### fct_data_quality_daily
One source table, store and day.

| Column | Meaning |
| --- | --- |
| data_quality_key | Hash of table, store and day |
| source_table | Table the rows came from |
| store_key | Link to dim_store |
| date_key | Link to dim_date. Empty when a rejected row had no usable date |
| received_rows | Accepted plus rejected |
| accepted_rows | Rows that passed |
| repaired_rows | Accepted rows with a value filled in (missing prices) |
| rejected_rows | Rows refused, for any of the reasons below |
| duplicate_rows | The same row sent twice |
| missing_value_rows | A required value was empty |
| bad_time_rows | Unreadable, in the future, or ending before it started |
| impossible_value_rows | Negative stock, zero quantity, an unknown product, or a line that does not fit the table (found by the Spark version only) |

## Reporting tables

These join the facts to the dimensions, so a dashboard needs only one table per chart.
Columns not listed here mean the same as in the fact tables above.

| Table | One row per | Extra columns |
| --- | --- | --- |
| rpt_operations_daily | store and day | transactions: number of transactions. stockouts_started: stockouts that began that day. scheduled_scans, completed_scans: robot scans planned and finished |
| rpt_store_product_daily | store, product and day | none |
| rpt_stockouts | stockout | stockout_date: day it started |
| rpt_attention | store and category | shelf_availability: on_shelf_observations / observations. record_mismatch_share: share of comparable days where record and shelf disagree. stockouts: number of stockouts. median_hours_to_refill: median of hours_to_refill. lost_revenue_share: lost / (revenue + lost). main_cause: what caused most of the loss. attention_rank: 1 has lost the most |
| rpt_data_quality_daily | source table, store and day | none |

## Planted problems

The generator damages these shares of rows and records the exact counts in
`data/raw/planted_issues.json`.

| Table | Problem | Rows | What cleaning does |
| --- | --- | --- | --- |
| sales | missing price | 700 | repairs with the list price |
| sales | duplicate | 1,167 | rejects |
| sales | unknown product | 233 | rejects |
| sales | zero quantity | 233 | rejects |
| sales | unreadable time | 117 | rejects |
| inventory | missing quantity | 432 | rejects |
| inventory | negative quantity | 346 | rejects |
| inventory | duplicate | 259 | rejects |
| shelf_observations | missing quantity | 990 | rejects |
| shelf_observations | duplicate | 660 | rejects |
| shelf_observations | time in the future | 83 | rejects |
| restocks | finished before requested | 272 | rejects |

Three time formats and inconsistent category names are also planted. Cleaning converts
them, so they reject nothing.

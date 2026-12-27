# Dashboards

`./run_pipeline.sh` writes a CSV per table to `data/tableau/`. Then
`python tableau/build_workbook.py` copies the same tables into `retailiq.hyper`, Tableau's
own format, and writes `tableau/RetailIQ.twbx`.

The workbook is generated and has not been opened in Tableau yet. Use this page to check
it, or to build the dashboards by hand.

## Building by hand

1. In Tableau, choose Connect, then More, and open `data/tableau/retailiq.hyper`.
2. Drag one table onto the canvas. Add each other table as its own data source (Data,
   New Data Source). Don't join them: they have different grains, so a join would
   repeat rows and inflate the sums.
3. Create the calculated fields below in the matching data source.
4. Build the sheets, then a dashboard of 1200 by 800 pixels for each section.
5. Show a `store_name` filter on each dashboard and apply it to all sheets that use that
   data source.

## Calculated fields

| Data source | Field | Formula |
| --- | --- | --- |
| rpt_operations_daily, rpt_store_product_daily | Shelf availability | `SUM([on_shelf_observations]) / SUM([observations])` |
| rpt_operations_daily | Lost revenue share | `SUM([estimated_lost_revenue]) / (SUM([revenue]) + SUM([estimated_lost_revenue]))` |
| rpt_operations_daily | Scans completed | `SUM([completed_scans]) / SUM([scheduled_scans])` |
| rpt_store_product_daily | Record mismatch | `SUM(IF [record_check] = 'empty shelf, stock on record' OR [record_check] = 'record below shelf count' THEN 1 ELSE 0 END) / SUM(IF [record_check] <> 'cannot compare' THEN 1 ELSE 0 END)` |
| rpt_store_product_daily | Product days | `COUNT([sku])` |
| rpt_stockouts | Stockouts | `COUNT([stockout_id])` |
| rpt_stockouts | Reported by robot | `SUM(IF [requested_by] = 'robot' THEN 1 ELSE 0 END) / COUNT([requested_by])` |
| rpt_data_quality_daily | Rejected share | `SUM([rejected_rows]) / SUM([received_rows])` |

Ratios are sums divided by sums. Averaging daily percentages would give a quiet day the
same weight as a busy one.

## The five dashboards

**1. Retail operations overview** (rpt_operations_daily, rpt_attention)
- Five numbers: revenue, shelf availability, stockouts, estimated lost revenue, scans completed
- Lines by day: revenue, shelf availability
- Bars: the top 12 store and category pairs from `rpt_attention`, colored by `main_cause`
- Bars: lost revenue share by store

**2. Inventory and shelf availability** (rpt_store_product_daily)
- Heatmap: shelf availability by store and category
- Bars: the ten products with the lowest shelf availability
- Stacked bars: product days by store, colored by `record_check`
- Bars: record mismatch by category

**3. Store and product performance** (rpt_store_product_daily)
- Bars: revenue by store, revenue by category, the ten products with the most revenue
- Scatter: revenue against shelf availability, one point per product

**4. Stockouts and restocking** (rpt_stockouts)
- Five numbers: stockouts, median `hours_to_refill`, median `hours_to_report`, share
  reported by a robot, estimated lost revenue
- Stacked bars by day, colored by `cause`
- Bars: median `hours_to_refill` by store, the ten products losing the most revenue,
  average `open_hours_out` by category and cause

**5. Data quality** (rpt_data_quality_daily)
- Five numbers: rows received, rows rejected, rejected share, prices repaired, duplicates
- Line: rejected share by day
- Bars: rejected share by source table and by store, rejected rows by kind of problem

## Checking the numbers

With no filter set, the dashboards for the default run should show:

| Number | Value |
| --- | --- |
| Revenue | $1,280,760 |
| Shelf availability | 94.6% |
| Stockouts | 12,755 |
| Estimated lost revenue | $57,983 |
| Scans completed | 96.4% (1,736 of 1,800) |
| Median hours to refill | 13.1 |
| Rows rejected | 4,792 of 528,594 |

## Looker Studio

Looker Studio is free and can read the CSV files (Create, Data source, File Upload).
Upload each table as its own source and use the same formulas without the square
brackets. With a real BigQuery project it can read the `retailiq_reporting` tables
directly. No Looker Studio report has been made for this project.

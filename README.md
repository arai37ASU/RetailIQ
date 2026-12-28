# RetailIQ Analytics

A grocery store can have a product in the back room and still lose the sale, because
nobody refilled the shelf. This project finds those gaps for ten stores and 96 products
over 90 days, estimates what they cost, and checks whether the data can be trusted.

![The operations overview in Tableau](docs/images/dashboard-overview.jpg)

**All of the data is synthetic.** A simulation in this repository makes it. The stores,
sales and robot scans are invented, and no company's or customer's data is used.

Built with Python, pandas, dbt, DuckDB, BigQuery SQL, Airflow, Docker, GitHub Actions
and Tableau.

## What it answers

Results for the default run (seed 42, 1 September to 29 November 2026):

| Question | Answer |
| --- | --- |
| Which store runs out most? | Store 10 Yuma, 1,406 of 12,755 stockouts |
| Which product is missing most often? | Sponges 6 ct, on the shelf in 92.3% of robot looks (all products: 94.6%) |
| How long does a refill take? | A median of 13.1 hours from request to refill, nights included. Two stores that refill faster take 3.0 and 4.3 hours |
| Where do records and shelves disagree? | On 7,204 of 85,314 comparable product-days (8.4%). In 6,626 of them the system shows stock but the shelf is empty |
| What needs attention first? | Beverages in Yuma, Tucson and Glendale. The stock was in the back room, so the fix is refilling, not ordering |
| Is the data reliable? | 4,792 of 528,594 dated store rows (0.9%) were rejected, each with a reason |

Sales in the period were $1,280,760. The model estimates that empty shelves lost
another $57,983.

Because the data is simulated, the estimate can be checked. The simulation knows how
many units customers wanted and couldn't buy: 12,652. The warehouse, which sees only
what a store would see, estimates 12,143. That is 4% too low.

## How it works

```mermaid
flowchart LR
    G[generate.py<br/>simulate, then damage] --> R[(raw CSV files)]
    R --> C[clean.py<br/>accept, repair or reject]
    C --> L[load.py]
    L --> W
    subgraph W[dbt on DuckDB or BigQuery]
        S[staging] --> I[intermediate] --> M[star schema] --> P[reporting tables]
    end
    P --> T[CSV files for<br/>Tableau]
    P --> Q[ask.py<br/>questions in plain language]
    A[Airflow] -. runs each step .-> C
```

1. **Generate.** `simulate.py` runs the stores hour by hour: customers buy, units go
   missing, robots scan at 10:00 and 18:00, staff refill, suppliers deliver.
   `generate.py` then damages the files the way real exports get damaged, and writes
   down how many rows it touched.
2. **Clean.** Every row is accepted, repaired or rejected with a reason. Nothing
   disappears without a record.
3. **Load.** Files go into DuckDB, or into BigQuery with `--to bigquery`.
4. **Transform and test.** dbt builds 30 models and runs 156 data tests and 3 unit tests.
5. **Export.** The five reporting tables are written as CSV files for dashboards.

### The star schema

```mermaid
erDiagram
    dim_store ||--o{ fct_sales : ""
    dim_product ||--o{ fct_sales : ""
    dim_date ||--o{ fct_sales : ""
    dim_store ||--o{ fct_inventory_daily : ""
    dim_product ||--o{ fct_inventory_daily : ""
    dim_date ||--o{ fct_inventory_daily : ""
    dim_store ||--o{ fct_stockouts : ""
    dim_product ||--o{ fct_stockouts : ""
    dim_date ||--o{ fct_stockouts : ""
    fct_stockouts ||--o{ fct_restocks : ends
```

There are seven fact tables. The other three are `fct_shelf_observations`,
`fct_robot_scans` and `fct_data_quality_daily`. Every table and column is described
in the [data dictionary](docs/data-dictionary.md).

![Lineage from the raw tables to the dashboards](docs/images/lineage.jpg)

## Running it

With Docker:

```bash
docker compose up --build pipeline
```

Or with Python 3.11 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
dbt deps --project-dir warehouse --profiles-dir warehouse
./run_pipeline.sh
```

The pipeline took 11 seconds on an 8 GB MacBook. Results go to `data/`, which git
ignores. No account or password is needed.

Run single dbt commands from inside `warehouse/`, for example `dbt docs generate` and
`dbt docs serve`.

If `dbt deps` fails with a certificate error on macOS, Python has no certificate list.
Use the one that comes with pip:

```bash
export SSL_CERT_FILE="$(python -c 'import pip._vendor.certifi as c; print(c.where())')"
```

### Airflow

```bash
docker compose --profile airflow up -d --build airflow
```

Open http://localhost:8081, choose `retailiq_pipeline` and press Trigger. There is no
login, so the port is open to your own computer only. The workflow has no schedule,
because the same seed always makes the same data.

![A finished run of the workflow](docs/images/airflow-run.jpg)

The red run to its left failed at the export step, before the Tableau library was moved out
of the container.

### BigQuery

The models are written for DuckDB and BigQuery. Where the two differ, a macro in
`warehouse/macros` picks the right SQL.

**This has run on a local BigQuery emulator, not on Google Cloud.** The check builds a
small dataset on both databases, runs all 156 data tests on both and compares totals
in eight tables. They match.

```bash
docker compose --profile bigquery up -d bigquery-emulator
python warehouse/run_on_emulator.py
```

To use a real project, sign in with `gcloud auth application-default login`, set
`GCP_PROJECT`, then run `python -m retailiq.load --to bigquery` and
`dbt build --target bigquery` from `warehouse/`. The profile refuses any query that
would scan more than 1 GB.

## Dashboards

The Tableau workbook isn't in this repository, because the free edition of Tableau Desktop
doesn't allow sharing workbook files. A Python script builds it after a pipeline run, with
the data inside. Open it in Tableau Desktop 2026.3 and choose Window, then Presentation
Mode, to see it without the editing panels.

There are five pages, with buttons across the top to move between them: overview, shelf
availability, stores and products, stockouts, and data quality. Click a store and the
rest of the page switches to it. Click the same store again to go back to all of them.

![Shelf availability by store and category](docs/images/dashboard-shelf-availability.jpg)

![Stockouts and restocking](docs/images/dashboard-stockouts.jpg)

Because the workbook comes from code, a change to a chart shows up in git as a few lines.
To build it:

```bash
pip install -r requirements-tableau.txt
python tableau/build_workbook.py
python tableau/check_workbook.py tableau/RetailIQ.twbx
```

The last command checks the file against the format rules that come with Tableau Desktop.
It needs a Mac with Tableau installed. [docs/dashboards.md](docs/dashboards.md) lists the charts and
formulas, and the numbers to expect.

## Asking questions

```bash
python -m retailiq.ask "which stores have the most stockouts?"
```

This answers eight common questions with SQL written by hand. It needs no language
model. The SQL is always printed with the answer.

For other questions, a model on your own computer can write the SQL, using
[Ollama](https://ollama.com):

```bash
python -m retailiq.ask --model llama3.2 "how many stockouts are still open?"
```

The query must be a single SELECT on the reporting tables, or it is refused. It then
runs on a read-only connection with a time limit and no access to files. The answer is
the rows from the database, never text from the model.

**Llama 3.2 isn't good enough to rely on.** On 12 test questions
(`python -m retailiq.evaluate_ask`) it got 6 right. Four queries failed and two ran but
gave a wrong number. Read the SQL before using an answer.

## Tests

| What | Count | Command |
| --- | --- | --- |
| Python tests | 62 | `pytest` |
| dbt data tests | 156 | `dbt build` in `warehouse/` |
| dbt unit tests | 3 | `dbt build` in `warehouse/` |
| Airflow workflow tests | 5 | in the Airflow image, see `ci.yml` |

The Python tests compare the cleaning step with the planted errors: each kind of bad
row must be found, in the right number, with nothing else rejected. One more checks that
the data dictionary lists every column. It needs a finished pipeline run. The dbt tests check
unique keys, missing values, allowed values, ranges and links between tables.

`.github/workflows/ci.yml` runs all of these and the BigQuery comparison on every push.

## Design decisions

**Clean in Python, give meaning in dbt.** Parsing three time formats and catching
duplicates is row-by-row work that suits pandas. What counts as a stockout is a business
rule, so it sits in SQL where an analyst can read and change it.

**Rejected rows are kept.** They go to their own table with a reason. The data-quality
dashboard is built from it, and a wrong rule can be found and undone.

**Rank by money, not by a score.** The attention list uses estimated lost revenue. A
weighted score would need weights that someone has to defend.

**Leave out empty-shelf hours when measuring how fast a product sells.** Counting them
would make the rate too low exactly where stockouts are worst.

**DuckDB by default.** It is one file and needs no server, so anyone can run the project
for free. The same models target BigQuery.

## Limitations

- The data is simulated. The numbers show that the pipeline works, and say nothing about
  real stores.
- Lost revenue is an estimate that assumes a steady selling rate through the day.
- Every run rebuilds all tables. At this size that takes seconds. A larger version would
  load only new days.
- DuckDB allows one writer at a time.

## Not done yet

- Publishing the workbook to Tableau Public
- Running on a real BigQuery project
- A Looker Studio report

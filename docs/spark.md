# Cleaning with Spark and HDFS

The pandas pipeline cleans 528,708 rows in about two seconds, so this project doesn't need
Spark. This part does the same work a second way, on a small Hadoop and Spark cluster, to
answer two questions: does a distributed version give exactly the same result, and at what
size does it start to pay?

**The cluster is five containers on one laptop.** It uses the real software and the same
interfaces a large cluster has, but one machine's processor, memory and disk. Nothing here
shows how Spark behaves across real servers, and nothing was run in production.

## How it fits together

```mermaid
flowchart LR
    RAW[(raw CSV files)] --> UP[upload]
    subgraph HDFS
        LAND[(landing)]
        STAGE[(clean_staging)]
        CLEAN[(clean<br/>Parquet by month)]
        SUM[(summary)]
    end
    UP --> LAND --> JOB[Spark: clean] --> STAGE
    STAGE --> CHECK{checks pass?}
    CHECK -- yes --> CLEAN
    CHECK -- no --> STOP[stop, keep the<br/>last good version]
    CLEAN --> SQL[Spark SQL: summarize] --> SUM
    CLEAN --> DOWN[download]
    SUM --> DOWN
    DOWN --> DUCK[load into DuckDB] --> DBT[the same dbt models]
    DBT --> CMP[compare totals<br/>with Spark's]
```

| Container | What it does |
| --- | --- |
| `namenode` | Knows which file is where in HDFS |
| `worker-1`, `worker-2` | Each stores HDFS blocks (DataNode) and runs Spark tasks |
| `spark-master` | Hands out workers to applications |
| `spark-driver` | Plans the jobs. Receives them over the network through Spark Connect |
| `spark-jobs` | Sends the jobs, then exits. Has a small Python package, no Java |

Every HDFS block is on both workers. Spark runs in its own standalone mode, without YARN.

## Running it

You need Docker with 4 GB of memory, and raw files from a normal pipeline run.

```bash
docker compose up --build pipeline
docker compose up -d --build --wait spark-driver
docker compose run --rm --build spark-jobs
```

The first build downloads Spark and Hadoop, about 1 GB. Then check that both versions agree:

```bash
docker compose run --rm spark-jobs python -m retailiq.spark.compare tables
docker compose run --rm spark-jobs python -m retailiq.spark.compare totals
```

While it runs, http://localhost:4040 shows the jobs, http://localhost:8082 the workers and
http://localhost:9870 the files in HDFS. None of them has a login, so they are open to your
own computer only.

`docker compose --profile spark stop` stops the cluster and keeps its data.

To build a warehouse from Spark's files with the existing dbt models:

```bash
export RETAILIQ_CLEAN_DIR="$PWD/data/spark" RETAILIQ_DUCKDB="$PWD/data/retailiq_spark.duckdb"
python -m retailiq.load
dbt build --project-dir warehouse --profiles-dir warehouse
python -m retailiq.spark.compare warehouse data/retailiq.duckdb
```

Airflow runs all of this as `retailiq_spark`. With both on one laptop, memory is tight, so
this runs the workflow once without the web page:

```bash
docker compose --profile airflow up -d --wait airflow-db
docker compose --profile airflow run --rm --build airflow \
    bash -c "airflow db migrate && airflow dags test retailiq_spark"
```

## The jobs

**Clean** (`clean.py`). Reads every value as text, so a bad one can still be kept in the
rejected rows. Then it parses three time formats, finds duplicates with a window function,
fills missing prices from the product list and gives each bad row the first reason that
applies. A line that doesn't fit the table's columns is rejected as `malformed_row`. A file
whose header has changed stops the job.

**Check** (`checks.py`). Reads the new files back from HDFS. The number of lines in each raw
file must equal accepted plus rejected rows. Keys must be unique and present, every store
and product must exist, no table may be empty, and no more than 5% of a table may be
rejected. If anything fails, the job lists every problem, exits with code 1 and leaves the
published version alone.

**Summarize** (`summarize.py`). Daily totals per store and category in Spark SQL. dbt works
out the same numbers separately, and the two are compared.

## Measured results

Measured on 28 December 2026 on an 8 GB MacBook with an M2 chip. pandas got 3.4 GB, about
what the whole cluster uses, and no swap. The cluster was stopped while pandas ran. The
larger sizes are copies of the default data with new ids. Raw numbers are in
`benchmarks/results.jsonl`, and `./benchmarks/run.sh` repeats the measurements.

### pandas and Spark

| Step | 1x | 10x | 20x | 40x |
| --- | --- | --- | --- | --- |
| Rows | 0.5 million | 5.3 million | 10.6 million | 21.1 million |
| Raw files | 24 MB | 269 MB | 554 MB | 1,126 MB |
| **Clean with pandas** | 2.0 s | 28.0 s | 64.5 s | ran out of memory |
| **Clean with Spark** | 27.0 s | 69.6 s | 96.7 s | 383.4 s |
| Spark: upload to HDFS | 2.1 s | 8.7 s | 21.9 s | 82.3 s |
| Spark: checks | 18.8 s | 22.7 s | 37.1 s | 136.5 s |
| Daily totals with DuckDB | 0.1 s | 0.6 s | 1.2 s | not measured |
| Daily totals with Spark SQL | 5.5 s | 10.7 s | 16.8 s | 140.6 s |

Cleaning, uploading and checking were timed once per size, the totals three times (the table
has the median). Single timings on this laptop vary a lot: Spark's 1x cleaning took between
27 and 57 seconds in separate runs during development.

**pandas was faster at every size it could finish.** Spark spends most of a small job
planning it and passing it between containers. The gap closes as the data grows, from 13
times slower to 1.5 times. pandas needed 0.3, 1.4 and 2.6 GB, and at 40x it was stopped for
passing its limit. Spark finished that size because it works in pieces and moves what
doesn't fit to disk.

The cluster was near its own limit there: twice the data took four times as long to clean,
and in the slowest stage of the daily totals more than half of the task time was garbage
collection.

This isn't a rule about pandas and Spark. On a computer with 16 GB, pandas would probably
manage 40x too. For the daily totals DuckDB was at least 13 times faster at every size
measured. The query is the same, though Spark's time includes writing the result to HDFS. **For this project's data, pandas and DuckDB are the right
choice, and they stay the default.**

### Choices inside Spark

At 10x, three runs each, taking turns after a warm-up:

| Question | Choice | Median | Range |
| --- | --- | --- | --- |
| Joining sales to products | **broadcast** | 1.25 s | 0.92 to 1.29 s |
| | sort-merge | 3.18 s | 2.37 to 3.69 s |
| Cleaning the sales table | **cache the checked rows** | 23.0 s | 19.0 to 26.9 s |
| | read them again each time | 36.8 s | 36.4 to 37.5 s |
| Reading one month of sales | one file | 0.53 s | 0.44 to 1.17 s |
| | **a folder per month** (3 files) | 0.32 s | 0.22 to 0.47 s |
| | a folder per day (90 files) | 1.75 s | 0.97 to 2.71 s |
| Reading all months | one file | 0.43 s | 0.27 to 0.45 s |
| | **a folder per month** | 0.35 s | 0.21 to 0.47 s |
| | a folder per day | 1.52 s | 1.37 to 1.73 s |
| Shuffle partitions | **8** | 1.63 s | 1.62 to 2.46 s |
| | 200, adaptive off | 1.74 s | 1.56 to 1.84 s |
| | 200, adaptive on | 1.59 s | 1.44 to 2.53 s |

The choices in bold are the ones the jobs use.

- **Broadcast join.** There are 96 products. Sending them to each worker is cheaper than
  moving every sale to the worker that holds its product.
- **Partitions.** Folders by day made reading slower, because each small file costs a trip
  to HDFS. Folders by month and a single file are too close to call at this size.
- **Shuffle partitions made no measurable difference** here. Eight is kept because it means
  fewer small tasks on a cluster with four task slots.
- **Cache less.** The first version cached the original text of every row, though only
  rejected rows need it. At 10x, garbage collection took more than half of the task time in
  the heaviest stages. Keeping the text for rejected rows only, and sorting before parsing instead of after, brought cleaning
  at 10x from 236 to 70 seconds. The 236 is one run of the older code.

## Tests

The Spark tests run on the real cluster, in their own HDFS folder. Without a cluster they
are skipped.

```bash
docker compose run --rm --build spark-jobs pytest tests/spark
```

There are 16. They check that:

- all eleven output tables match the pandas version, value by value, and that the comparison
  notices one changed cell
- the daily totals match pandas
- the small table is broadcast, a month filter skips the other folders, and every file is
  stored twice
- a broken line is rejected, a changed header stops the job, and a missing file is named
- an export with a tenth of its times damaged isn't published, and the last good version
  stays untouched
- the checks find missing rows, empty tables, repeated keys, missing keys and unknown stores

`./cluster/check_failover.sh` stops one worker without warning and reads the sales table
again. GitHub Actions runs all of this.

## Limitations

- **One machine.** Both workers share a laptop's processor, disk and memory, so adding a
  worker adds no real capacity. Network costs between servers don't appear either.
- **One NameNode.** If it stops, HDFS stops. A production cluster has a standby.
- **No security.** There are no logins, no Kerberos and no encryption. The ports are open to
  the local computer only.
- **Copied data.** The larger sizes are copies of the same simulated stores with new ids, so
  their patterns repeat and compress well. No table has a badly skewed key.
- **Everything is redone each run.** There is no incremental load. A new export replaces the
  old one.
- **Publishing takes two renames.** A reader in the moment between them would find no data.
  Table formats such as Iceberg or Delta Lake solve this.
- **Two sets of rules.** The cleaning rules exist in pandas and in Spark. The tests catch a
  rule changed in only one place, but both have to be edited.

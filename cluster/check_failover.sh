#!/bin/sh
# Stop one of the two workers and read the data anyway. Every block is stored on both, so
# HDFS and Spark should carry on with the one that is left. Run a Spark job first.
set -eu
cd "$(dirname "$0")/.."

count() {
    docker compose --progress quiet run --rm -T --no-deps spark-jobs python - <<'PYTHON'
from retailiq.spark import hdfs
from retailiq.spark.session import connect

sales = connect().read.parquet(f"{hdfs.CLEAN}/sales")
print(sales.selectExpr("count(*) as sales", "sum(quantity) as units").first())
PYTHON
}

before=$(count)
echo "two workers: $before"
trap 'docker compose --progress quiet --profile spark start worker-2' EXIT
docker compose --progress quiet --profile spark kill worker-2
after=$(count)
echo "one worker:  $after"
[ -n "$before" ] && [ "$before" = "$after" ]

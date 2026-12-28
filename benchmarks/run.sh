#!/bin/sh
# Measure the pandas and Spark versions of the same work, and Spark's tuning choices.
#
#   ./benchmarks/run.sh            everything, about half an hour on an 8 GB MacBook
#   ./benchmarks/run.sh pandas     one part: pandas, spark or tuning
#
# Needs data/raw from a pipeline run. Results are added to benchmarks/results.jsonl.
# The Spark cluster is stopped while pandas is measured, so the two never compete.
set -eu
cd "$(dirname "$0")/.."
SIZES="${SIZES:-1 10 20 40}"
PARTS="${*:-pandas spark tuning}"
RESULTS=benchmarks/results.jsonl

MEMORY=3400m  # for pandas and DuckDB: about what the whole cluster uses

run() {  # size, how to start the container, measure.py arguments
    size=$1 start=$2; shift 2
    # shellcheck disable=SC2086
    if ! $start -v "$PWD/benchmarks:/app/benchmarks" \
        -e BENCH_SIZE="$size" -e RETAILIQ_DATA_DIR="/app/data/bench/$size" \
        -e RETAILIQ_HDFS_ROOT="/retailiq_bench/$size" \
        "$IMAGE" python -m benchmarks.measure "$@" > "$OUTPUT"; then
        # Running out of memory is a result too.
        echo "{\"size\": \"$size\", \"test\": \"$1\", \"engine\": \"${2:-}\", \"error\": \"did not finish\"}" >> "$OUTPUT"
    fi
    grep '^{' "$OUTPUT" | tee -a "$RESULTS"
}

alone() {
    IMAGE=retailiq-analytics-pipeline
    size=$1; shift
    run "$size" "docker run --rm --memory $MEMORY --memory-swap $MEMORY -v $PWD/data:/app/data" "$@"
}

on_cluster() {
    IMAGE=spark-jobs
    size=$1; shift
    run "$size" "docker compose --profile spark run --rm -T" "$@"
}

OUTPUT=$(mktemp)
trap 'rm -f "$OUTPUT"' EXIT
docker compose --profile spark build -q spark-jobs
for n in $SIZES; do
    [ -d "data/bench/${n}x/raw" ] || docker compose run --rm -T \
        -v "$PWD/benchmarks:/app/benchmarks" pipeline python -m benchmarks.make_data "$n"
done

for part in $PARTS; do
    case $part in
    pandas)
        docker compose --profile spark stop spark-driver spark-master worker-1 worker-2 namenode
        for n in $SIZES; do
            alone "${n}x" clean pandas
            # Reads what pandas wrote, so there is nothing to measure if pandas failed.
            if [ -f "data/bench/${n}x/clean/load_audit.parquet" ]; then
                alone "${n}x" summary duckdb
            fi
        done ;;
    spark)
        docker compose up -d --wait spark-driver
        for n in $SIZES; do
            on_cluster "${n}x" clean spark
            on_cluster "${n}x" summary spark
        done ;;
    tuning)
        docker compose up -d --wait spark-driver
        on_cluster 10x tuning ;;
    esac
done

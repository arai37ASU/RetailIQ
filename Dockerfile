FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false DBT_TARGET_PATH=/tmp/dbt-target DBT_LOG_PATH=/tmp/dbt-logs \
    RETAILIQ_DUCKDB=/app/data/retailiq.duckdb PYTEST_ADDOPTS="-p no:cacheprovider"

WORKDIR /app

# Dependencies first so code changes don't reinstall them.
COPY requirements.txt requirements-dev.txt requirements-spark.txt ./
RUN pip install -r requirements-dev.txt -r requirements-spark.txt

COPY warehouse ./warehouse
# This runs as root, so remove its log folder or the user below couldn't write there.
RUN dbt deps --project-dir warehouse --profiles-dir warehouse && rm -rf /tmp/dbt-*
COPY pyproject.toml run_pipeline.sh ./
COPY retailiq ./retailiq
COPY tests ./tests

RUN useradd --create-home retail && mkdir data && chown retail data
USER retail

CMD ["./run_pipeline.sh"]

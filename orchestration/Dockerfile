# Airflow plus the pipeline. Build from the project root (docker compose does).
FROM apache/airflow:3.4.1-python3.12

# The pipeline has its own virtualenv, so its packages and Airflow's can't conflict.
USER root
RUN mkdir -p /opt/retailiq/data && chown -R airflow:root /opt/retailiq
USER airflow
COPY requirements.txt requirements-spark.txt /opt/retailiq/
RUN /usr/python/bin/python3 -m venv /opt/retailiq/venv \
    && /opt/retailiq/venv/bin/pip install --no-cache-dir \
        -r /opt/retailiq/requirements.txt -r /opt/retailiq/requirements-spark.txt

# For the workflow tests only.
RUN pip install --no-cache-dir "pytest>=8"

COPY --chown=airflow:root warehouse /opt/retailiq/warehouse
RUN cd /opt/retailiq/warehouse && ../venv/bin/dbt deps --profiles-dir .
COPY retailiq /opt/retailiq/retailiq
COPY orchestration/dags /opt/airflow/dags
COPY orchestration/tests /opt/airflow/tests

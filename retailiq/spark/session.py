"""Connect to the cluster."""

import warnings

from retailiq import config

# PySpark warns about pandas 3 on import. These jobs never turn Spark data into pandas.
warnings.filterwarnings("ignore", message="PySpark does not yet fully support pandas")

SETTINGS = {
    # The stores' local time. Timestamps with an offset are turned into this.
    "spark.sql.session.timeZone": config.STORE_TIMEZONE,
    # An unreadable value should be caught by a cleaning rule, not stop the job.
    "spark.sql.ansi.enabled": "false",
}


def connect():
    from pyspark.sql import SparkSession
    spark = SparkSession.builder.remote(config.SPARK_URL).create()
    for name, value in SETTINGS.items():
        spark.conf.set(name, value)
    return spark

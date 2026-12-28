"""Fixtures for the tests that run on the real cluster, in their own HDFS folder."""

import os
import shutil
import socket

import pytest

from retailiq import config

config.HDFS_ROOT = "/retailiq_test"  # before anything imports retailiq.spark.hdfs


def cluster_is_up() -> bool:
    try:
        for address in ((config.HDFS_HOST, 9870), ("spark-driver", 15002)):
            socket.create_connection(address, timeout=3).close()
        return True
    except OSError:
        return False


def pytest_collection_modifyitems(items):
    here = os.path.dirname(__file__)
    mine = [item for item in items if str(item.path).startswith(here)]
    if not mine or cluster_is_up():
        return
    if os.environ.get("REQUIRE_SPARK"):
        pytest.exit("REQUIRE_SPARK is set, but the cluster can't be reached", returncode=1)
    for item in mine:
        item.add_marker(pytest.mark.skip(reason="the Spark cluster isn't running"))


@pytest.fixture(scope="session")
def spark():
    from retailiq.spark.session import connect
    session = connect()
    yield session
    session.stop()


@pytest.fixture(scope="session")
def fs():
    from retailiq.spark import hdfs
    filesystem = hdfs.connect()
    hdfs.remove(filesystem, config.HDFS_ROOT)
    yield filesystem
    hdfs.remove(filesystem, config.HDFS_ROOT)


@pytest.fixture(scope="session")
def raw_dir(damaged, tmp_path_factory):
    """Fourteen days of damaged CSV files, the same ones the pandas tests use."""
    folder = tmp_path_factory.mktemp("raw")
    for name, table in damaged[0].items():
        table.to_csv(folder / f"{name}.csv", index=False)
    return folder


@pytest.fixture(scope="session")
def published(spark, fs, raw_dir):
    """The small dataset cleaned, checked and published once."""
    from retailiq.spark import checks, clean, hdfs
    from retailiq.spark.tables import TABLES
    hdfs.upload(fs, raw_dir, list(TABLES))
    counts = clean.clean_all(spark)
    checks.check(spark)
    hdfs.promote(fs)
    return counts


@pytest.fixture
def broken_raw(fs, published, raw_dir, tmp_path):
    """A copy of the raw files that a test may damage. The good ones go back afterwards."""
    from retailiq.spark import hdfs
    from retailiq.spark.tables import TABLES
    folder = tmp_path / "raw"
    shutil.copytree(raw_dir, folder)
    yield folder
    hdfs.upload(fs, raw_dir, list(TABLES))

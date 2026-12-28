"""The Spark jobs on the real cluster: right answers, and safe behaviour on bad input."""

import contextlib
import io

import pandas as pd
import pytest

from retailiq import config

pytestmark = pytest.mark.spark
hdfs = pytest.importorskip("retailiq.spark.hdfs", reason="requirements-spark.txt isn't installed")
pytest.importorskip("pyspark", reason="requirements-spark.txt isn't installed")

from retailiq.spark import checks, clean, compare, job, summarize  # noqa: E402
from retailiq.spark.tables import TABLES  # noqa: E402


def plan_of(rows) -> str:
    text = io.StringIO()
    with contextlib.redirect_stdout(text):
        rows.explain()
    return text.getvalue()


def files_in(fs, folder):
    return sorted(path for path in fs.find(folder) if path.endswith(".parquet"))


# --- the same answer as the pandas step -------------------------------------------------

def test_every_value_matches_the_pandas_step(published, fs, cleaned, damaged, tmp_path):
    accepted, rejected = cleaned
    for name, table in accepted.items():
        table.to_parquet(tmp_path / f"{name}.parquet", index=False)
    rejected.to_parquet(tmp_path / "rejected_rows.parquet", index=False)
    pd.DataFrame([{"source_table": name, "rows_received": len(damaged[0][name]),
                   "rows_accepted": len(accepted[name])} for name in TABLES]
                 ).to_parquet(tmp_path / "load_audit.parquet", index=False)
    hdfs.download(fs, hdfs.CLEAN, tmp_path / "spark")

    assert compare.compare_tables(tmp_path, tmp_path / "spark") == {}


def test_the_comparison_notices_one_changed_value(published, fs, cleaned, tmp_path):
    """Otherwise the test above could pass because it compares nothing."""
    hdfs.download(fs, hdfs.CLEAN, tmp_path / "spark")
    for name, table in cleaned[0].items():
        table = table.copy()
        if name == "stores":
            table.loc[0, "city"] = "Somewhere else"
        table.to_parquet(tmp_path / f"{name}.parquet", index=False)
    cleaned[1].to_parquet(tmp_path / "rejected_rows.parquet", index=False)
    pd.read_parquet(tmp_path / "spark/load_audit").to_parquet(tmp_path / "load_audit.parquet")

    assert compare.compare_tables(tmp_path, tmp_path / "spark") == {"stores": "2 different row(s)"}


def test_daily_totals_match_pandas(published, spark, cleaned):
    summarize.summarize(spark)
    rows = spark.read.parquet(f"{hdfs.SUMMARY}/daily_store_category").collect()
    sales, seen = cleaned[0]["sales"], cleaned[0]["shelf_observations"]

    assert len(rows) == 14 * 10 * 8  # days, stores, categories
    assert sum(r.units_sold for r in rows) == sales["quantity"].sum()
    assert sum(r.revenue for r in rows) == pytest.approx((sales["quantity"] * sales["unit_price"]).sum())
    assert sum(r.observations for r in rows) == len(seen)
    assert sum(r.on_shelf_observations for r in rows) == (seen["observed_units"] > 0).sum()


# --- how the work is done ---------------------------------------------------------------

def test_the_small_table_is_broadcast(published, spark):
    raw = {name: clean.read_landing(spark, TABLES[name]) for name in ("sales", "products")}
    products = clean.check_rows(raw["products"], TABLES["products"], None, None).where("reason is null")
    plan = plan_of(clean.check_rows(raw["sales"], TABLES["sales"], products, None))
    assert "BroadcastHashJoin" in plan
    assert "SortMergeJoin" not in plan


def test_a_month_filter_skips_the_other_folders(published, spark):
    sales = spark.read.parquet(f"{hdfs.CLEAN}/sales")
    assert "PartitionFilters: [isnotnull(month" in plan_of(sales.where("month = '2026-09'"))


def test_every_file_is_stored_twice(published, fs):
    files = files_in(fs, hdfs.CLEAN)
    assert files
    assert {fs.info(path)["replication"] for path in files} == {2}


# --- bad input --------------------------------------------------------------------------

def test_a_broken_line_is_rejected_and_the_rest_survives(broken_raw, spark, fs, published):
    with (broken_raw / "stockouts.csv").open("a") as file:
        file.write("999999,1,1001,2026-09-02 10:00:00,,no_stock_in_store,extra,columns\n")
    hdfs.upload(fs, broken_raw, ["stockouts"])
    target = f"{config.HDFS_ROOT}/one_table"

    counts = clean.clean_table(clean.read_landing(spark, TABLES["stockouts"]), TABLES["stockouts"],
                               None, None, target, cache=True)

    assert counts["accepted"] == published["stockouts"]["accepted"]
    reasons = spark.read.parquet(f"{target}/rejected_rows").select("reason").collect()
    assert [row.reason for row in reasons] == ["malformed_row"]


def test_a_changed_header_stops_the_job(broken_raw, spark, fs):
    path = broken_raw / "stores.csv"
    path.write_text(path.read_text().replace("store_id,store_name", "store_name,store_id"))
    hdfs.upload(fs, broken_raw, ["stores"])
    with pytest.raises(Exception, match="(?i)header"):
        clean.read_landing(spark, TABLES["stores"]).collect()


def test_too_many_bad_rows_are_not_published(broken_raw, fs, monkeypatch, capsys):
    """The whole job, on an export where every tenth sale has no usable time."""
    sales = pd.read_csv(broken_raw / "sales.csv")
    sales.loc[::10, "sold_at"] = "not a time"
    sales.to_csv(broken_raw / "sales.csv", index=False)
    hdfs.upload(fs, broken_raw, ["sales"])
    before = files_in(fs, hdfs.CLEAN)
    monkeypatch.setattr("sys.argv", ["job", "clean"])

    assert job.main() == 1

    message = capsys.readouterr().err
    assert "clean failed: QualityError" in message and "sales: 10" in message
    assert files_in(fs, hdfs.CLEAN) == before  # the last good version is untouched


def test_a_missing_file_is_named(fs, tmp_path):
    with pytest.raises(FileNotFoundError, match="stores"):
        hdfs.upload(fs, tmp_path, ["stores"])


@pytest.fixture
def staged(spark, fs, published):
    """A copy of the good stockouts and what they refer to, for a test to spoil."""
    folder = f"{config.HDFS_ROOT}/spoiled"
    for name in ("stores", "products", "stockouts", "rejected_rows/file=stockouts"):
        spark.read.parquet(f"{hdfs.CLEAN}/{name}").write.parquet(f"{folder}/{name}", mode="overwrite")
    return folder


@pytest.mark.parametrize("damage, expected", [
    ("select * from good limit 10", "but 10 were accepted"),
    ("select * from good where false", "no usable rows"),
    ("select * from good union all (select * from good limit 3)", "3 repeated key(s)"),
    ("select nullif(stockout_id, 1) as stockout_id, * except (stockout_id) from good", "1 row(s) without a key"),
    ("select if(stockout_id <= 2, 77, store_id) as store_id, * except (store_id) from good",
     "2 row(s) with a store_id that isn't in stores"),
])
def test_the_checks_find_damaged_output(spark, staged, damage, expected):
    good = spark.read.parquet(f"{hdfs.CLEAN}/stockouts")
    good.createOrReplaceTempView("good")
    spark.sql(damage).write.parquet(f"{staged}/stockouts", mode="overwrite")

    problems = checks.check_table(spark, TABLES["stockouts"], staged)

    assert any(expected in problem for problem in problems), problems


def test_the_replaced_version_is_kept(spark, fs):
    folders = {name: f"{config.HDFS_ROOT}/promote/{name}" for name in ("CLEAN", "STAGING", "PREVIOUS")}
    with pytest.MonkeyPatch.context() as patch:
        for name, path in folders.items():
            patch.setattr(hdfs, name, path)
        for version in ("one", "two"):
            fs.pipe_file(f"{hdfs.STAGING}/version.txt", version.encode())
            hdfs.promote(fs)
        assert fs.cat_file(f"{hdfs.CLEAN}/version.txt") == b"two"
        assert fs.cat_file(f"{hdfs.PREVIOUS}/version.txt") == b"one"
        assert not fs.exists(hdfs.STAGING)
        with pytest.raises(FileNotFoundError):
            hdfs.promote(fs)
        assert fs.cat_file(f"{hdfs.CLEAN}/version.txt") == b"two"

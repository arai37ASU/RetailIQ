"""The synthetic tables have to agree with each other."""

import pandas as pd

from retailiq.generate import START
from retailiq.simulate import simulate


def test_same_seed_gives_the_same_data(simulated):
    again, lost = simulate(START, days=14, seed=1)
    assert lost == simulated[1]
    for name, table in simulated[0].items():
        pd.testing.assert_frame_equal(table, again[name])


def test_every_product_and_store_exists(simulated):
    tables = simulated[0]
    for name in ("sales", "inventory", "shelf_observations", "stockouts", "restocks"):
        assert tables[name]["product_id"].isin(tables["products"]["product_id"]).all()
        assert tables[name]["store_id"].isin(tables["stores"]["store_id"]).all()


def test_nothing_is_sold_while_the_shelf_is_empty(simulated):
    """Sales happen before the shelf empties, or after it is refilled."""
    sales, stockouts = simulated[0]["sales"], simulated[0]["stockouts"]
    pairs = stockouts.dropna(subset=["resolved_at"]).merge(sales, on=["store_id", "product_id"])
    # Times inside one hour are spread at random, so compare whole hours.
    inside = (pairs["sold_at"].dt.floor("h") > pairs["started_at"].dt.floor("h")) & (
        pairs["sold_at"].dt.floor("h") < pairs["resolved_at"].dt.floor("h"))
    assert not inside.any()


def test_refills_finish_after_they_are_requested(simulated):
    refills = simulated[0]["restocks"]
    assert (refills["completed_at"] >= refills["requested_at"]).all()
    assert (refills["units_restocked"] > 0).all()


def test_failed_scans_have_no_observations(simulated):
    scans, seen = simulated[0]["robot_scans"], simulated[0]["shelf_observations"]
    failed = scans.loc[scans["scan_status"] == "failed", "scan_id"]
    assert len(failed) > 0
    assert not seen["scan_id"].isin(failed).any()

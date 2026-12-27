"""Simulate ten stores hour by hour. All of it is made up.

The simulation knows how many units are really on each shelf and in each back
room. The store's inventory system doesn't: it only sees sales and typed-in
deliveries. Stolen or damaged units stay on record, and some deliveries are typed in
too small. That is what makes records disagree with shelves, and records that are
too high delay reordering and cause long stockouts.

Each open hour, for every store and product:
  1. due refills move units from the back room to the shelf
  2. customers buy what is on the shelf, and a few units vanish unrecorded
  3. at 10:00 and 18:00 a robot scans the shelves and asks for refills
After closing, the system records its stock count and reorders what looks low.
"""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from retailiq.catalog import CATEGORIES, STORES

OPEN_HOUR, CLOSE_HOUR = 8, 22
SCAN_HOURS = (10, 18)
# Share of a day's demand in each open hour: a lunch bump and an evening peak.
HOUR_WEIGHTS = np.array([4, 5, 6, 8, 9, 8, 6, 6, 8, 11, 12, 9, 5, 3], dtype=float)
HOUR_WEIGHTS /= HOUR_WEIGHTS.sum()
WEEKDAY_DEMAND = np.array([0.90, 0.88, 0.92, 0.98, 1.10, 1.22, 1.15])  # Monday first

FAILED_SCAN_CHANCE = 0.04
STAFF_NOTICE_CHANCE = 0.05  # per hour, for an empty shelf nobody has reported
CYCLE_COUNT_CHANCE = 1 / 45  # per day, a person recounts and corrects the record
SHORT_ENTRY_CHANCE = 0.06  # a delivery typed in as smaller than it was
REFILL_REQUEST_LEVEL = 0.25  # refill when the robot sees a quarter of a full shelf or less

NEVER = np.inf


def build_reference_tables():
    stores = pd.DataFrame(
        [(n, f"Store {n:02d} {city}", city, "AZ") for n, city, *_ in STORES],
        columns=["store_id", "store_name", "city", "state"])
    categories = pd.DataFrame(
        [(i, name, lead) for i, (name, (lead, _, _)) in enumerate(CATEGORIES.items(), start=1)],
        columns=["category_id", "category_name", "supplier_lead_days"])
    rows = []
    for category_id, (_, (_, _, items)) in enumerate(CATEGORIES.items(), start=1):
        for name, price in items:
            product_id = 1001 + len(rows)
            rows.append((product_id, f"SKU-{product_id}", name, category_id, price))
    products = pd.DataFrame(
        rows, columns=["product_id", "sku", "product_name", "category_id", "list_price"])
    return stores, categories, products


def simulate(start: datetime, days: int, seed: int) -> tuple[dict[str, pd.DataFrame], int]:
    """The nine tables, and how many units customers wanted but couldn't buy.

    No store would know that last number. It is only used to check the estimate
    of lost sales that the warehouse makes from the data a store would have.
    """
    rng = np.random.default_rng(seed)
    stores, categories, products = build_reference_tables()
    n_stores, n_products = len(stores), len(products)
    shape = (n_stores, n_products)
    store_ids = stores["store_id"].to_numpy()
    product_ids = products["product_id"].to_numpy()

    busy = np.array([s[2] for s in STORES])[:, None]
    refill_hours = np.array([s[3] for s in STORES])[:, None]
    loss_rate = np.array([s[4] for s in STORES])[:, None]
    lead_days = np.repeat([c[0] for c in CATEGORIES.values()], 12)[None, :]
    base_demand = np.repeat([c[1] for c in CATEGORIES.values()], 12)[None, :]
    popularity = rng.lognormal(0, 0.45, (1, n_products))
    daily_demand = base_demand * popularity * busy * rng.lognormal(0, 0.15, shape)

    capacity = np.ceil(np.clip(daily_demand * 3, 6, None)).astype(int)
    shelf = capacity.copy()
    backroom = np.ceil(daily_demand * (lead_days + 1)).astype(int)
    recorded = shelf + backroom
    reorder_level = np.ceil(daily_demand * (lead_days + 2)).astype(int)
    order_up_to = np.ceil(daily_demand * (lead_days + 5)).astype(int) + capacity
    arriving = np.zeros((days + 10, *shape), dtype=int)
    on_order = np.zeros(shape, dtype=int)

    refill_asked = np.full(shape, NEVER)  # hours since the start of the simulation
    refill_due = np.full(shape, NEVER)
    asked_by_robot = np.zeros(shape, dtype=bool)
    empty_since = np.full(shape, NEVER)
    stock_in_back = np.zeros(shape, dtype=bool)

    sales, inventory, scans, observations, stockouts, refills = [], [], [], [], [], []
    lost_units = np.zeros(shape, dtype=int)  # wanted but not on the shelf

    def ask_for_refill(mask, now, by_robot):
        mask = mask & np.isinf(refill_asked)
        delay = rng.gamma(4.0, refill_hours / 4.0, shape)
        refill_asked[mask] = now
        refill_due[mask] = (now + delay)[mask]
        asked_by_robot[mask] = by_robot

    for day in range(days):
        weekday = (start + timedelta(days=day)).weekday()
        backroom += arriving[day]
        typed_short = (rng.random(shape) < SHORT_ENTRY_CHANCE) * rng.uniform(0.3, 0.8, shape)
        recorded += arriving[day] - np.floor(arriving[day] * typed_short).astype(int)
        on_order -= arriving[day]

        for step, hour in enumerate(range(OPEN_HOUR, CLOSE_HOUR)):
            now = day * 24 + hour

            # 1. Refills. One with an empty back room waits for the next delivery.
            units = np.minimum(capacity - shelf, backroom)
            ready = (refill_due <= now) & (units > 0)
            minutes = rng.uniform(0, 0.5, shape)
            for s, p in zip(*np.nonzero(ready), strict=True):
                done_at = now + minutes[s, p]
                stockout_number = None
                if np.isfinite(empty_since[s, p]):
                    stockout_number = len(stockouts) + 1
                    stockouts.append((stockout_number, s, p, empty_since[s, p], done_at,
                                      "shelf_not_refilled" if stock_in_back[s, p]
                                      else "no_stock_in_store"))
                refills.append((s, p, refill_asked[s, p], done_at, units[s, p],
                                "robot" if asked_by_robot[s, p] else "staff", stockout_number))
            shelf[ready] += units[ready]
            backroom[ready] -= units[ready]
            refill_asked[ready] = refill_due[ready] = empty_since[ready] = NEVER

            # 2. Sales, limited by what is on the shelf, then unrecorded losses.
            wanted = rng.poisson(daily_demand * HOUR_WEIGHTS[step] * WEEKDAY_DEMAND[weekday])
            sold = np.minimum(wanted, shelf)
            lost_units += wanted - sold
            shelf -= sold
            recorded -= sold
            s, p = np.nonzero(sold)
            sales.append(np.column_stack([np.full(len(s), now), s, p, sold[s, p]]))
            shelf -= rng.binomial(shelf, loss_rate / len(HOUR_WEIGHTS))

            newly_empty = (shelf == 0) & np.isinf(empty_since)
            empty_since[newly_empty] = (now + rng.uniform(0.5, 1.0, shape))[newly_empty]
            stock_in_back[newly_empty] = backroom[newly_empty] > 0

            # 3. Robot scans, and staff noticing empty shelves.
            if hour in SCAN_HOURS:
                completed = rng.random(n_stores) > FAILED_SCAN_CHANCE
                started = now + 0.98 - rng.uniform(0, 0.05, n_stores)
                misread = rng.choice([-1, 0, 1], size=shape, p=[0.03, 0.94, 0.03])
                seen = np.where(shelf == 0, 0, np.maximum(shelf + misread, 0))
                missed = rng.random(shape) < 0.01  # a product hidden from the camera
                confidence = np.clip(rng.normal(0.94, 0.04, shape), 0.5, 1).round(2)
                for i in range(n_stores):
                    scans.append((len(scans) + 1, i, started[i], 18 + rng.integers(0, 12),
                                  "completed" if completed[i] else "failed"))
                    if completed[i]:
                        p = np.nonzero(~missed[i])[0]
                        observations.append(np.column_stack([
                            np.full(len(p), len(scans)), np.full(len(p), i), p,
                            np.full(len(p), started[i]), seen[i, p], capacity[i, p],
                            confidence[i, p]]))
                looks_low = (seen <= capacity * REFILL_REQUEST_LEVEL) & ~missed & completed[:, None]
                ask_for_refill(looks_low, now + 1.0, by_robot=True)
            noticed = (shelf == 0) & (rng.random(shape) < STAFF_NOTICE_CHANCE)
            ask_for_refill(noticed, now + 1.0, by_robot=False)

        # After closing: recounts, the daily stock record, and supplier orders.
        recounted = rng.random(shape) < CYCLE_COUNT_CHANCE
        recorded[recounted] = (shelf + backroom)[recounted]
        s, p = np.indices(shape)
        inventory.append(np.column_stack([
            np.full(shape[0] * shape[1], day), s.ravel(), p.ravel(), recorded.ravel()]))
        order = np.where(recorded + on_order < reorder_level, order_up_to - recorded - on_order, 0)
        order = np.maximum(order, 0)
        for lead in np.unique(lead_days):
            due = lead_days[0] == lead
            arriving[day + lead][:, due] += order[:, due]
        on_order += order

    # Shelves still empty at the end are open stockouts with no end time.
    for s, p in zip(*np.nonzero(np.isfinite(empty_since)), strict=True):
        stockouts.append((len(stockouts) + 1, s, p, empty_since[s, p], np.nan,
                          "shelf_not_refilled" if stock_in_back[s, p] else "no_stock_in_store"))

    def at(hours):
        return pd.Timestamp(start) + pd.to_timedelta(np.round(np.asarray(hours, float) * 3600), "s")

    # Group each store-hour's sales into baskets of about three products.
    lines = pd.DataFrame(np.concatenate(sales), columns=["hour", "s", "p", "quantity"])
    lines = lines.sample(frac=1, random_state=seed).sort_values(["hour", "s"], kind="stable")
    size = lines.groupby(["hour", "s"])["p"].transform("size")
    place = lines.groupby(["hour", "s"]).cumcount()
    lines["basket"] = place * np.ceil(size / 3).astype(int) // size
    basket = lines.groupby(["hour", "s", "basket"], sort=True).ngroup()
    minute = np.random.default_rng(seed + 1).uniform(0, 0.99, basket.max() + 1)
    price = products["list_price"].to_numpy()[lines["p"]]
    sales_table = pd.DataFrame({
        "sale_line_id": np.arange(1, len(lines) + 1),
        "transaction_id": basket.to_numpy() + 1,
        "store_id": store_ids[lines["s"]], "product_id": product_ids[lines["p"]],
        "sold_at": at(lines["hour"].to_numpy() + minute[basket]),
        "quantity": lines["quantity"].to_numpy(), "unit_price": price})

    stock = np.concatenate(inventory)
    inventory_table = pd.DataFrame({
        "snapshot_date": (pd.Timestamp(start) + pd.to_timedelta(stock[:, 0], "D")).date,
        "store_id": store_ids[stock[:, 1]], "product_id": product_ids[stock[:, 2]],
        "recorded_on_hand": np.maximum(stock[:, 3], 0)})

    scan = pd.DataFrame(scans, columns=["scan_id", "s", "started", "minutes", "scan_status"])
    scan_table = pd.DataFrame({
        "scan_id": scan["scan_id"], "store_id": store_ids[scan["s"]],
        "started_at": at(scan["started"]),
        "finished_at": at(scan["started"] + scan["minutes"] / 60),
        "scan_status": scan["scan_status"]})

    seen = np.concatenate(observations)
    observation_table = pd.DataFrame({
        "observation_id": np.arange(1, len(seen) + 1), "scan_id": seen[:, 0].astype(int),
        "store_id": store_ids[seen[:, 1].astype(int)],
        "product_id": product_ids[seen[:, 2].astype(int)],
        "observed_at": at(seen[:, 3]), "observed_units": seen[:, 4].astype(int),
        "shelf_capacity": seen[:, 5].astype(int), "confidence": seen[:, 6]})

    out = pd.DataFrame(stockouts, columns=["stockout_id", "s", "p", "start", "end", "cause"])
    stockout_table = pd.DataFrame({
        "stockout_id": out["stockout_id"], "store_id": store_ids[out["s"]],
        "product_id": product_ids[out["p"]], "started_at": at(out["start"]),
        "resolved_at": at(out["end"]), "cause": out["cause"]})

    refill = pd.DataFrame(refills, columns=["s", "p", "asked", "done", "units", "by", "stockout_id"])
    refill_table = pd.DataFrame({
        "restock_id": np.arange(1, len(refill) + 1), "store_id": store_ids[refill["s"]],
        "product_id": product_ids[refill["p"]],
        "stockout_id": refill["stockout_id"].astype("Int64"),
        "requested_at": at(refill["asked"]), "completed_at": at(refill["done"]),
        "units_restocked": refill["units"], "requested_by": refill["by"]})

    return {"stores": stores, "categories": categories, "products": products,
            "sales": sales_table, "inventory": inventory_table, "robot_scans": scan_table,
            "shelf_observations": observation_table, "stockouts": stockout_table,
            "restocks": refill_table}, int(lost_units.sum())

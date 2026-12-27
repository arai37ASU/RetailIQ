"""Measure how often a local model writes correct SQL: python -m retailiq.evaluate_ask

Each question has SQL written by hand. The model is right when its first row
contains the same values as the first row of the hand-written query, whatever the
columns are called. None of these questions are in the prompt.
"""

import argparse
import time

import duckdb

from retailiq import ask, sql_guard

AVAILABILITY = "sum(on_shelf_observations) * 1.0 / sum(observations)"
CASES = [
    ("How many stockouts were there in total?", "select count(*) from rpt_stockouts"),
    ("Which store had the most stockouts?",
     "select store_name from rpt_stockouts group by 1 order by count(*) desc limit 1"),
    ("What was the total revenue across all stores?",
     "select sum(revenue) from rpt_operations_daily"),
    ("Which category had the highest revenue?",
     "select category_name from rpt_store_product_daily group by 1 order by sum(revenue) desc limit 1"),
    ("Which product had the lowest shelf availability?",
     f"select product_name from rpt_store_product_daily group by 1 order by {AVAILABILITY} limit 1"),
    ("How many robot scans failed?",
     "select sum(scheduled_scans - completed_scans) from rpt_operations_daily"),
    ("What is the median number of hours to refill a stockout in Yuma?",
     "select median(hours_to_refill) from rpt_stockouts where city = 'Yuma'"),
    ("How many stockouts are still open?", "select count(*) from rpt_stockouts where is_open"),
    ("Which source table had the most duplicate rows?",
     "select source_table from rpt_data_quality_daily group by 1 order by sum(duplicate_rows) desc limit 1"),
    ("How many units of Whole Milk 1 gal were sold?",
     "select sum(units_sold) from rpt_store_product_daily where product_name = 'Whole Milk 1 gal'"),
    ("Which store and category is ranked first for attention?",
     "select store_name, category_name from rpt_attention where attention_rank = 1"),
    ("How many transactions happened on weekends?",
     "select sum(transactions) from rpt_operations_daily where is_weekend"),
]


def same(expected, actual) -> bool:
    if isinstance(expected, str):
        return expected == actual
    try:
        return abs(float(expected) - float(actual)) <= 0.005 * max(1, abs(float(expected)))
    except (TypeError, ValueError):
        return False


def main():
    parser = argparse.ArgumentParser(description="Score a local model on fixed questions.")
    parser.add_argument("--model", default="llama3.2")
    model = parser.parse_args().model
    results = {"correct": 0, "wrong answer": 0, "SQL failed": 0, "refused": 0}
    seconds = []
    with ask.connect() as conn:
        for question, gold in CASES:
            expected = conn.execute(gold).fetchone()
            start = time.perf_counter()
            sql = ask.write_sql(conn, question, model)
            seconds.append(time.perf_counter() - start)
            try:
                rows = ask.run(conn, sql)[1]
                first = rows.iloc[0].tolist() if len(rows) else []
                found = all(any(same(e, a) for a in first) for e in expected)
                outcome = "correct" if found else "wrong answer"
            except sql_guard.UnsafeQuery:
                outcome = "refused"
            except duckdb.Error:
                outcome = "SQL failed"
            results[outcome] += 1
            print(f"{outcome:<13} {question}\n              {' '.join(sql.split())[:170]}")
    print(f"\n{model}: {results} of {len(CASES)}, median {sorted(seconds)[len(seconds) // 2]:.1f}s")


if __name__ == "__main__":
    main()

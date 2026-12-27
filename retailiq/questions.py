"""Questions that are answered without a language model.

Each has hand-written, tested SQL. A question matches when every group in `words`
has at least one word in it. The answer sentence is filled in from the first row.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Question:
    example: str
    words: tuple[tuple[str, ...], ...]
    sql: str
    answer: str


AVAILABILITY = "sum(on_shelf_observations) * 1.0 / sum(observations)"

QUESTIONS = [
    Question(
        "Which stores have the most stockouts?",
        (("store",), ("stockout", "stock out", "out of stock", "run out")),
        """select store_name, count(*) as stockouts,
                  round(sum(estimated_lost_revenue), 2) as estimated_lost_revenue
           from rpt_stockouts group by store_name order by stockouts desc, store_name""",
        "{store_name} has the most stockouts: {stockouts:,}.",
    ),
    Question(
        "Which products have the lowest shelf availability?",
        (("product", "item", "sku"), ("availab", "on shelf", "on the shelf")),
        f"""select product_name, category_name,
                   round({AVAILABILITY}, 4) as shelf_availability
            from rpt_store_product_daily group by product_name, category_name
            order by shelf_availability, product_name limit 10""",
        "{product_name} has the lowest shelf availability: {shelf_availability:.1%}.",
    ),
    Question(
        "Which stores have the lowest shelf availability?",
        (("store",), ("availab", "on shelf", "on the shelf")),
        f"""select store_name, round({AVAILABILITY}, 4) as shelf_availability
            from rpt_store_product_daily group by store_name
            order by shelf_availability, store_name""",
        "{store_name} has the lowest shelf availability: {shelf_availability:.1%}.",
    ),
    Question(
        "How long does it take to restock products?",
        (("how long", "time", "hours", "slow", "fast"), ("restock", "refill")),
        """select store_name, round(median(hours_to_refill), 1) as median_hours_to_refill,
                  count(hours_to_refill) as refills
           from rpt_stockouts group by store_name
           order by median_hours_to_refill desc, store_name""",
        "{store_name} is slowest, with a median of {median_hours_to_refill} hours, nights included.",
    ),
    Question(
        "Where do inventory records disagree with the shelf?",
        (("record", "inventory", "system"), ("disagree", "mismatch", "wrong", "differ", "match")),
        """select store_name,
                  round(avg(case when record_check = 'consistent' then 0.0 else 1.0 end), 4)
                      as mismatch_share,
                  count(*) as days_compared
           from rpt_store_product_daily where record_check <> 'cannot compare'
           group by store_name order by mismatch_share desc, store_name""",
        "{store_name} disagrees most often: {mismatch_share:.1%} of product-days compared.",
    ),
    Question(
        "What needs attention first?",
        (("attention", "priority", "prioritize", "focus", "worst"),),
        """select attention_rank, store_name, category_name, estimated_lost_revenue,
                  shelf_availability, main_cause
           from rpt_attention order by attention_rank limit 10""",
        "{category_name} at {store_name}, with about ${estimated_lost_revenue:,.0f} in "
        "estimated lost sales. Main cause: {main_cause}.",
    ),
    Question(
        "How reliable is the incoming data?",
        (("data",), ("reliab", "quality", "complete", "reject", "clean")),
        """select source_table, sum(received_rows) as received_rows,
                  sum(rejected_rows) as rejected_rows,
                  round(sum(rejected_rows) * 1.0 / sum(received_rows), 4) as rejected_share
           from rpt_data_quality_daily group by source_table
           order by rejected_share desc, source_table""",
        "{source_table} has the most rejected rows: {rejected_share:.2%} of {received_rows:,}.",
    ),
    Question(
        "Which category sells the most?",
        (("category", "categories"), ("sell", "sales", "revenue")),
        """select category_name, round(sum(revenue), 2) as revenue, sum(units_sold) as units_sold
           from rpt_store_product_daily group by category_name order by revenue desc""",
        "{category_name} sells the most: ${revenue:,.0f}.",
    ),
]


def find(text: str) -> Question | None:
    text = text.lower()
    matches = [q for q in QUESTIONS
               if all(any(word in text for word in group) for group in q.words)]
    return max(matches, key=lambda q: len(q.words), default=None)

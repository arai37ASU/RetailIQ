"""The cleaning step against known problems."""

import pandas as pd
import pytest

from retailiq.clean import clean_all, parse_times


def test_every_planted_problem_is_found(damaged, cleaned):
    planted, (accepted, rejected) = damaged[1], cleaned
    found = rejected.groupby(["source_table", "reason"]).size()
    for table, issues in planted.items():
        for issue, count in issues.items():
            if issue == "missing_price":  # repaired, not rejected
                assert (accepted[table]["quality_issue"] == issue).sum() == count
            else:
                assert found.get((table, issue), 0) == count, (table, issue)
    planted_rejects = sum(n for issues in planted.values()
                          for issue, n in issues.items() if issue != "missing_price")
    assert len(rejected) == planted_rejects  # nothing good was refused


def test_no_row_disappears(damaged, cleaned):
    accepted, rejected = cleaned
    for name, table in damaged[0].items():
        assert len(table) == len(accepted[name]) + (rejected["source_table"] == name).sum()


def test_cleaned_values_match_the_original_data(simulated, cleaned):
    """Times from all three formats come back exactly as they were."""
    before = simulated[0]["sales"].set_index("sale_line_id")
    after = cleaned[0]["sales"].set_index("sale_line_id")
    before = before.loc[after.index]
    assert (after["sold_at"] == before["sold_at"]).all()
    assert (after["unit_price"] == before["unit_price"]).all()


@pytest.mark.parametrize("text", [
    "2026-09-01 14:30:00",      # local
    "09/01/2026 02:30:00 PM",   # US style, still local
    "2026-09-01T21:30:00Z",     # UTC, seven hours ahead of Arizona
])
def test_three_time_formats_mean_the_same_moment(text):
    assert parse_times(pd.Series([text]))[0] == pd.Timestamp("2026-09-01 14:30:00")


@pytest.mark.parametrize("text", ["0000-00-00 00:00:00", "yesterday", None])
def test_unreadable_times_are_not_guessed(text):
    assert parse_times(pd.Series([text], dtype="object")).isna()[0]


def test_rejected_rows_keep_the_original_values(cleaned):
    rejected = cleaned[1]
    row = rejected[rejected["reason"] == "invalid_timestamp"].iloc[0]
    assert "0000-00-00 00:00:00" in row["original_row"]


def test_clean_input_passes_untouched(simulated):
    raw = {name: table.copy() for name, table in simulated[0].items()}
    for table in raw.values():
        for column in table.select_dtypes("datetime"):
            table[column] = table[column].dt.strftime("%Y-%m-%d %H:%M:%S")
    accepted, rejected = clean_all(raw)
    assert rejected.empty
    assert {name: len(t) for name, t in accepted.items()} == {name: len(t) for name, t in raw.items()}

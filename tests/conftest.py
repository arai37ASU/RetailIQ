"""Build a small dataset once and share it between the tests."""

import pytest

from retailiq.clean import clean_all
from retailiq.generate import START, damage
from retailiq.simulate import simulate


@pytest.fixture(scope="session")
def simulated():
    return simulate(START, days=14, seed=1)


@pytest.fixture(scope="session")
def damaged(simulated):
    """(raw tables, planted issue counts), as read back from CSV."""
    import io

    import pandas as pd
    tables, planted = damage(simulated[0], seed=1)
    return {name: pd.read_csv(io.StringIO(table.to_csv(index=False)))
            for name, table in tables.items()}, planted


@pytest.fixture(scope="session")
def cleaned(damaged):
    return clean_all(damaged[0])

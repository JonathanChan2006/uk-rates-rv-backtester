import numpy as np
import pandas as pd
import pytest

from rvbt.data.loaders import MarketData

GRID = np.round(np.concatenate([np.arange(1, 61) / 12.0, np.arange(5.5, 25.5, 0.5)]), 4)


def make_market(n_days: int = 400, seed: int = 0, flat: float | None = None) -> MarketData:
    """Synthetic market: two curves on business days.

    ``flat`` gives both curves the same constant rate at every maturity. Otherwise
    the curves are upward sloping and wander randomly, and the gilt curve carries
    a mean-reverting spread over the OIS curve.
    """
    dates = pd.bdate_range("2020-01-01", periods=n_days)
    if flat is not None:
        table = pd.DataFrame(flat, index=dates, columns=GRID)
        return MarketData({"gilt": table.copy(), "ois": table.copy()},
                          pd.Series(flat, index=dates, name="sonia"))

    rng = np.random.default_rng(seed)
    level = 0.03 + np.cumsum(rng.normal(0, 0.0005, n_days))
    slope = 0.0005 + np.cumsum(rng.normal(0, 0.00002, n_days))
    ois = level[:, None] + slope[:, None] * np.sqrt(GRID)[None, :]

    spread = np.zeros(n_days)
    for k in range(1, n_days):
        spread[k] = 0.9 * spread[k - 1] + rng.normal(0, 0.0002)
    gilt = ois + spread[:, None] * (GRID / 10.0)[None, :]

    return MarketData(
        {"gilt": pd.DataFrame(gilt, index=dates, columns=GRID),
         "ois": pd.DataFrame(ois, index=dates, columns=GRID)},
        pd.Series(level - 0.001, index=dates, name="sonia"),
    )


@pytest.fixture
def market() -> MarketData:
    return make_market()

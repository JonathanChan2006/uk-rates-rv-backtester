import numpy as np
import pandas as pd
import pytest

from conftest import make_market
from rvbt.engine import Backtester
from rvbt.portfolio import gilt_vs_ois
from rvbt.signals import (fit_local_level, kalman_zscore, local_level_filter, q_for_gain,
                          rolling_zscore, steady_gain)
from rvbt.strategy import ZScoreMeanReversion


def simulate(n, q, seed=0):
    """A random-walk level with shock variance q, observed with noise of variance 1."""
    rng = np.random.default_rng(seed)
    level = np.cumsum(rng.normal(scale=np.sqrt(q), size=n))
    return pd.Series(level + rng.normal(size=n), index=pd.bdate_range("2016-01-04", periods=n))


def test_filter_uses_no_future_data():
    s = simulate(300, q=0.5)
    changed = s.copy()
    changed.iloc[200:] += 50.0
    pd.testing.assert_frame_equal(local_level_filter(s, 0.5).iloc[:200],
                                  local_level_filter(changed, 0.5).iloc[:200])
    pd.testing.assert_series_equal(kalman_zscore(s, 0.5, 60).iloc[:200],
                                   kalman_zscore(changed, 0.5, 60).iloc[:200])


def test_gain_settles_and_inverts():
    for q in (0.001, 0.5, 20.0):
        gain = local_level_filter(simulate(2000, q), q)["gain"].iloc[-1]
        assert gain == pytest.approx(steady_gain(q), rel=1e-6)
        assert q_for_gain(steady_gain(q)) == pytest.approx(q, rel=1e-9)


def test_level_update_is_gain_times_surprise():
    f = local_level_filter(simulate(100, q=0.5), 0.5).dropna()
    np.testing.assert_allclose(f["level"], f["predicted"] + f["gain"] * f["surprise"])


def test_fit_recovers_the_ratio():
    for q in (0.1, 2.0):
        est = fit_local_level(simulate(4000, q, seed=1))
        assert 0.7 * q < est["q"] < 1.4 * q
        assert est["r"] == pytest.approx(1.0, rel=0.15)


def test_engine_accepts_a_precomputed_signal():
    md = make_market(n_days=400, seed=3)
    bt = Backtester(md, gilt_vs_ois(5.0))
    strat = ZScoreMeanReversion(entry=1.0, exit=0.3, stop=4.0, max_hold=30)
    default = bt.run(strat, window=40).ledger
    supplied = bt.run(strat, window=40, z=rolling_zscore(bt.yield_bp, 40)).ledger
    pd.testing.assert_frame_equal(default, supplied)
    assert default["position"].abs().sum() > 0  # the comparison is not of two empty runs

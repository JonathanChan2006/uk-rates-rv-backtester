import numpy as np
import pandas as pd
import pytest

from conftest import make_market
from rvbt.analytics import summary
from rvbt.engine import PARTS, Backtester
from rvbt.execution import ZERO_COST, CostModel
from rvbt.portfolio import butterfly, gilt_vs_ois
from rvbt.signals import rolling_zscore
from rvbt.strategy import ZScoreMeanReversion


class AlwaysLongFrom:
    """Test strategy: wants direction +1 from its n-th call onward."""

    def __init__(self, n):
        self.n = n
        self.reset()

    def reset(self):
        self.calls, self.last_event = 0, ""

    def on_close(self, z, carry=None):
        self.calls += 1
        return 1 if self.calls > self.n else 0


def test_zscore_uses_no_future_data():
    s = pd.Series(np.random.default_rng(0).normal(size=300)).cumsum()
    changed = s.copy()
    changed.iloc[200:] += 50.0
    pd.testing.assert_series_equal(rolling_zscore(s, 60).iloc[:200], rolling_zscore(changed, 60).iloc[:200])


def test_strategy_state_machine():
    strat = ZScoreMeanReversion(entry=2.0, exit=0.5, stop=4.0, max_hold=60)
    zs = [0.0, 2.5, 1.0, 0.3, -2.2, -4.5, -3.0, -1.9, -2.1]
    #          enter hold  exit  enter stop  wait  re-arm enter
    assert [strat.on_close(z) for z in zs] == [0, 1, 1, 0, -1, 0, 0, 0, -1]


def test_strategy_time_stop_then_waits_for_reset():
    strat = ZScoreMeanReversion(entry=2.0, exit=0.5, stop=4.0, max_hold=3)
    positions = [strat.on_close(z) for z in [2.5, 2.5, 2.5, 2.5, 2.5, 1.5, 2.5]]
    assert positions == [1, 1, 1, 0, 0, 0, 1]


def test_decision_trades_next_day_and_earns_from_then(market):
    bt = Backtester(market, gilt_vs_ois(5.0), costs=ZERO_COST)
    ledger = bt.run(AlwaysLongFrom(10)).ledger
    # Calls are numbered from 1, so the 11th call (row 10) is the first to want +1.
    assert ledger["order"].iloc[10] == 1
    assert ledger["position"].iloc[10] == 0  # not yet traded
    assert ledger["position"].iloc[11] == 1  # traded on the next close
    assert ledger["gross"].iloc[11] == 0     # and earned nothing on the day it traded
    expected = bt._unit_pnl[list(PARTS)].iloc[12].sum()
    assert ledger["gross"].iloc[12] == pytest.approx(expected)


def test_no_lookahead_truncated_run_matches_full_run():
    full_market = make_market(400)
    cut = full_market.dates[299]
    strat = ZScoreMeanReversion(entry=1.0, exit=0.2)
    full = Backtester(full_market, gilt_vs_ois(5.0)).run(strat, window=40).ledger.loc[:cut]
    part = Backtester(full_market.truncate(cut), gilt_vs_ois(5.0)).run(strat, window=40).ledger
    assert (full["position"] != 0).any()
    pd.testing.assert_frame_equal(full, part)


def test_spread_trade_is_dv01_neutral_and_sized_correctly():
    md = make_market(3, flat=0.04)
    risk = 10_000.0

    # Both curves up 10bp together: a DV01-neutral trade makes nothing.
    both = make_market(3, flat=0.04)
    for name in ("gilt", "ois"):
        both.curves[name].iloc[2] += 10e-4
    pnl = Backtester(both, gilt_vs_ois(5.0), risk).run(AlwaysLongFrom(0)).ledger["gross"]
    assert abs(pnl.iloc[2]) < 0.001 * risk

    # Gilt yield alone up 1bp: the spread widens 1bp, direction +1 loses risk_per_bp.
    md.curves["gilt"].iloc[2] += 1e-4
    pnl = Backtester(md, gilt_vs_ois(5.0), risk).run(AlwaysLongFrom(0)).ledger["gross"]
    assert pnl.iloc[2] == pytest.approx(-risk, rel=2e-3)


def test_butterfly_ignores_parallel_shift():
    md = make_market(3, flat=0.04)
    md.curves["gilt"].iloc[2] += 10e-4
    pnl = Backtester(md, butterfly(2.0, 5.0, 10.0), 10_000.0).run(AlwaysLongFrom(0)).ledger["gross"]
    # Not exactly zero: longer bonds have more convexity. Small next to 10bp * 10,000.
    assert abs(pnl.iloc[2]) < 0.02 * 10_000.0


def test_costs_charged_once_per_entry_and_exit(market):
    costs = CostModel({"gilt": 0.5, "ois": 0.25})
    result = Backtester(market, gilt_vs_ois(5.0), 10_000.0, costs).run(
        ZScoreMeanReversion(entry=1.0, exit=0.2), window=40)
    changes = result.ledger["position"].diff().abs().fillna(0).sum()
    assert changes > 0
    assert result.ledger["cost"].sum() == pytest.approx(changes * 7_500.0)


def test_ledger_and_trade_table_agree(market):
    result = Backtester(market, gilt_vs_ois(5.0)).run(ZScoreMeanReversion(entry=1.0, exit=0.2), window=40)
    ledger = result.ledger
    assert np.allclose(ledger["net"], ledger[list(PARTS)].sum(axis=1) - ledger["cost"])
    assert result.trades["net"].sum() == pytest.approx(ledger["net"].sum())
    stats = summary(result)
    assert stats["net_bp"] == pytest.approx(stats["gross_bp"] - stats["cost_bp"])
    assert stats["carry_bp"] + stats["roll_bp"] + stats["curve_bp"] == pytest.approx(stats["gross_bp"])


def test_same_close_diagnostic_trades_one_day_earlier(market):
    bt = Backtester(market, gilt_vs_ois(5.0), costs=ZERO_COST)
    assert bt.run(AlwaysLongFrom(10), lag=0).ledger["position"].iloc[10] == 1
    assert bt.run(AlwaysLongFrom(10), lag=1).ledger["position"].iloc[10] == 0
    with pytest.raises(ValueError):
        bt.run(AlwaysLongFrom(10), lag=2)


def test_carry_filter_blocks_trades_that_cost_money_to_hold():
    strat = ZScoreMeanReversion(entry=2.0, exit=0.5, min_carry=0.0)
    # z > 2 wants direction +1. Direction +1 earns `carry`, so negative carry blocks it.
    assert strat.on_close(2.5, carry=-3.0) == 0
    assert strat.last_event == "skipped: carry"
    assert strat.on_close(2.5, carry=+3.0) == 1
    strat.reset()
    # z < -2 wants direction -1, which earns minus `carry`.
    assert strat.on_close(-2.5, carry=+3.0) == 0
    assert strat.on_close(-2.5, carry=-3.0) == -1


def test_running_carry_matches_realised_carry_and_roll(market):
    bt = Backtester(market, gilt_vs_ois(5.0), costs=ZERO_COST)
    k = 50
    dt = (bt.dates[k + 1] - bt.dates[k]).days / 365.0
    realised = bt._unit_pnl[["carry", "roll"]].iloc[k + 1].sum() / bt.risk_per_bp
    assert bt.carry_bp.iloc[k] * dt == pytest.approx(realised, rel=1e-3, abs=1e-6)


def test_smoothing_and_carry_filter_use_no_future_data():
    full_market = make_market(400)
    cut = full_market.dates[299]
    strat = ZScoreMeanReversion(entry=1.0, exit=0.2, min_carry=0.0)
    kwargs = dict(window=40, smooth=5)
    full = Backtester(full_market, gilt_vs_ois(5.0)).run(strat, **kwargs).ledger.loc[:cut]
    part = Backtester(full_market.truncate(cut), gilt_vs_ois(5.0)).run(strat, **kwargs).ledger
    pd.testing.assert_frame_equal(full, part)


def test_schedule_matches_strategy_run_on_same_positions(market):
    bt = Backtester(market, gilt_vs_ois(5.0))
    by_strategy = bt.run(ZScoreMeanReversion(entry=1.0, exit=0.2), window=40).ledger
    by_schedule = bt.run_schedule(by_strategy["position"]).ledger
    pd.testing.assert_series_equal(by_strategy["net"], by_schedule["net"])


def test_schedule_on_a_window_charges_entry_and_exit(market):
    bt = Backtester(market, gilt_vs_ois(5.0), 10_000.0, CostModel({"gilt": 0.5, "ois": 0.25}))
    dates = bt.dates[100:106]
    ledger = bt.run_schedule(pd.Series([0, 1, 1, 1, 0, 0], index=dates)).ledger
    assert ledger["cost"].tolist() == [0, 7_500.0, 0, 0, 7_500.0, 0]
    assert ledger["gross"].iloc[1] == 0 and ledger["gross"].iloc[5] == 0
    assert ledger["gross"].iloc[2:5].abs().sum() > 0

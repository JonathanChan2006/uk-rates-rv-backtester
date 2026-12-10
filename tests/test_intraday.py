import numpy as np
import pandas as pd
import pytest

from rvbt.intraday import Rules, hedge_table, run, summary

G_HALF, S_HALF = 0.005, 0.0025  # half bid-offer of the gilt future and the SONIA basket
RULES = Rules(hedge_days=5)


def make_panel(n_days=12, beta=7.0, noise=0.004, seed=0, bump=None, wander=False):
    """Minute quotes where the gilt future moves ``beta`` times the SONIA basket, plus noise.

    ``bump`` = (day number, start minute, end minute, size) adds a temporary
    gap to the gilt price, which the strategy should fade. With ``wander`` the
    noise accumulates through the day, so the gap drifts far enough to trade on.
    """
    rng = np.random.default_rng(seed)
    frames = []
    for i, date in enumerate(pd.bdate_range("2024-01-02", periods=n_days)):
        minute = np.arange(481, 1081)
        sonia = 95.0 + np.cumsum(rng.normal(scale=0.002, size=len(minute)))
        shocks = rng.normal(scale=noise, size=len(minute))
        gilt = 98.0 + beta * (sonia - 95.0) + (np.cumsum(shocks) if wander else shocks)
        if bump is not None and bump[0] == i:
            gilt = gilt + np.where((minute >= bump[1]) & (minute < bump[2]), bump[3], 0.0)
        time = pd.Timestamp(date, tz="Europe/London") + pd.to_timedelta(minute, unit="min")
        frames.append(pd.DataFrame({"time": time, "date": date, "minute": minute,
                                    "g_bid": gilt - G_HALF, "g_ask": gilt + G_HALF,
                                    "s_bid": sonia - S_HALF, "s_ask": sonia + S_HALF}))
    return pd.concat(frames, ignore_index=True)


def test_hedge_ratio_is_recovered_from_earlier_days_only():
    panel = make_panel()
    hedge = hedge_table(panel, RULES)
    assert hedge.index[0] == panel["date"].unique()[5]  # needs five earlier days
    assert hedge["beta"].between(6.5, 7.5).all()
    changed = panel.copy()
    last_day = changed["date"] == changed["date"].max()
    changed.loc[last_day, ["g_bid", "g_ask"]] += np.linspace(0, 5, last_day.sum())[:, None]
    assert hedge_table(changed, RULES).iloc[-1].equals(hedge.iloc[-1])  # a day's own data never enters its hedge


def test_fades_a_temporary_gap_and_pays_the_quoted_spread():
    panel = make_panel(bump=(8, 660, 720, 0.055))  # gilt 5.5 ticks rich from 11:00 to 12:00 on day 8
    trades, daily = run(panel, RULES)
    day = panel["date"].unique()[8]
    t = trades[trades["date"] == day].iloc[0]
    assert t["direction"] == -1                      # gilt rich: sell the gilt future
    assert t["entry_time"].hour == 11 and t["entry_time"].minute == 1  # decided on 11:00, traded on 11:01
    assert t["exit_reason"] == "target"
    assert t["gross"] > 0.03
    assert t["cost"] == pytest.approx(2 * (G_HALF + abs(t["beta"]) * S_HALF))  # in and out, both legs
    assert t["net"] == pytest.approx(t["gross"] - t["cost"])
    assert daily.at[day, "net"] == pytest.approx(trades.loc[trades["date"] == day, "net"].sum())


def test_same_minute_execution_is_better_and_only_a_diagnostic():
    panel = make_panel(bump=(8, 660, 720, 0.055))
    honest, _ = run(panel, RULES)
    cheat, _ = run(panel, Rules(hedge_days=5, lag=0))
    day = panel["date"].unique()[8]
    assert cheat[cheat["date"] == day].iloc[0]["entry_time"].minute == 0
    assert (cheat["entry_time"] == cheat["decision_time"]).all()
    assert (honest["entry_time"] > honest["decision_time"]).all()
    with pytest.raises(ValueError):
        run(panel, Rules(lag=2))


def test_nothing_is_held_overnight_or_opened_outside_hours():
    panel = make_panel(n_days=60, noise=0.004, seed=3, wander=True)  # the gap drifts, so it trades
    trades, _ = run(panel, RULES)
    assert len(trades) > 10
    entry_minute = trades["entry_time"].dt.hour * 60 + trades["entry_time"].dt.minute
    exit_minute = trades["exit_time"].dt.hour * 60 + trades["exit_time"].dt.minute
    assert (trades["entry_time"].dt.date == trades["exit_time"].dt.date).all()
    assert entry_minute.between(9 * 60 + 1, 16 * 60 + 31).all()  # decisions 09:00-16:30, traded a minute later
    assert (exit_minute <= 17 * 60 + 31).all()
    assert set(trades["exit_reason"]) <= {"target", "stop", "end of day"}


def test_later_data_does_not_change_earlier_trades():
    panel = make_panel(n_days=30, noise=0.004, seed=3, wander=True)
    trades, _ = run(panel, RULES)
    cut_day = panel["date"].unique()[20]
    changed = panel.copy()
    later = (changed["date"] > cut_day) | ((changed["date"] == cut_day) & (changed["minute"] > 780))
    changed.loc[later, ["g_bid", "g_ask"]] += 3.0
    cutoff = pd.Timestamp(cut_day, tz="Europe/London") + pd.Timedelta(minutes=780)
    before = lambda t: t[t["exit_time"] <= cutoff].reset_index(drop=True)
    pd.testing.assert_frame_equal(before(trades), before(run(changed, RULES)[0]))
    assert len(before(trades)) > 5


def test_summary_adds_up():
    panel = make_panel(n_days=30, noise=0.004, seed=3, wander=True)
    trades, daily = run(panel, RULES)
    s = summary(trades, daily)
    assert s["net_ticks"] == pytest.approx(s["gross_ticks"] - s["cost_ticks"])
    assert s["trades"] == len(trades) and s["days"] == 25

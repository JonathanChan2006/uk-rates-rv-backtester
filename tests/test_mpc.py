import datetime as dt

import numpy as np
import openpyxl
import pandas as pd
import pytest

from rvbt.mpc import MinuteGrid, load_decisions, slope


def make_panel():
    """One day, 11:50 to 17:05. At noon SONIA prices drop 0.03 (rates +3bp) and the gilt future drops 0.20."""
    minute = np.arange(710, 1026)
    sonia = np.where(minute >= 720, 95.00 - 0.03, 95.00) + np.where(minute >= 900, -0.01, 0.0)  # another +1bp at 15:00
    gilt = np.where(minute >= 720, 98.00 - 0.20, 98.00) + np.where(minute >= 900, -0.05, 0.0)
    return pd.DataFrame({"date": pd.Timestamp("2024-02-01"), "minute": minute,
                         "g_bid": gilt - 0.005, "g_ask": gilt + 0.005,
                         "s_bid": sonia - 0.0025, "s_ask": sonia + 0.0025})


def test_moves_are_in_bp_and_ticks_with_the_right_sign():
    m = MinuteGrid(make_panel()).moves("11:59", "12:10").iloc[0]
    assert m["sonia_bp"] == pytest.approx(3.0)     # price down 0.03 is rates up 3bp
    assert m["gilt_ticks"] == pytest.approx(-20.0)


def test_missing_minutes_are_filled_from_earlier_only():
    panel = make_panel()
    panel = panel[~panel["minute"].isin([718, 719])]  # no quote at 11:58 or 11:59
    m = MinuteGrid(panel).moves("11:59", "12:10").iloc[0]
    assert m["sonia_bp"] == pytest.approx(3.0)        # 11:59 uses the 11:57 quote, not the post-announcement one
    gone = make_panel()
    gone = gone[~gone["minute"].between(710, 719)]    # nothing at all before noon
    assert np.isnan(MinuteGrid(gone).moves("11:59", "12:10").iloc[0]["sonia_bp"])


def test_follow_trades_a_minute_later_and_pays_the_spread_twice():
    t = MinuteGrid(make_panel()).follow("11:59", "12:10", "17:00").iloc[0]
    assert t["sonia_bp"]["direction"] == 1            # rates rose, so bet on them rising
    assert t["sonia_bp"]["gross"] == pytest.approx(1.0)   # the further 1bp at 15:00
    assert t["sonia_bp"]["cost"] == pytest.approx(0.5)    # two half-spreads of 0.25bp
    assert t["sonia_bp"]["net"] == pytest.approx(0.5)
    assert t["gilt_ticks"]["direction"] == -1
    assert t["gilt_ticks"]["gross"] == pytest.approx(5.0)
    assert t["gilt_ticks"]["cost"] == pytest.approx(1.0)


def test_follow_does_not_earn_the_move_it_is_reacting_to():
    panel = make_panel()
    t = MinuteGrid(panel).follow("11:59", "12:00", "12:10").iloc[0]  # signal ends on the jump itself
    assert t["sonia_bp"]["gross"] == pytest.approx(0.0)              # filled at 12:01, after the jump


def test_load_decisions(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bank Rate Decisions"
    ws.append([None, None, "Bank Rate"])
    ws.append([None, None, 0.0075])  # an undated starting value, as in the real file
    ws.append([None, dt.datetime(2020, 1, 30), 0.0075, 0.0075, 0.0075, 0.005])
    ws.append([None, dt.datetime(2020, 3, 11), 0.0025, 0.0025, 0.0025, 0.0025])
    ws.append([None, dt.datetime(2020, 3, 26), 0.0025, 0.0025, None, 0.0025])
    ws.append([None, dt.datetime(2020, 5, 7), 0.005, 0.005, 0.005, 0.0025])
    path = tmp_path / "votes.xlsx"
    wb.save(path)
    d = load_decisions(path)
    assert list(d["decision"]) == ["hold", "cut", "hold", "hike"]
    assert list(d["change_bp"].iloc[1:]) == [-50.0, 0.0, 25.0]
    assert list(d["dissent"]) == [1, 0, 0, 1] and list(d["voters"]) == [3, 3, 2, 3]
    assert list(d["scheduled"]) == [True, False, True, True]  # 11 March 2020 was an emergency cut


def test_slope_recovers_a_known_line():
    x = pd.Series(np.arange(20.0))
    r = slope(x, 3 * x + 1 + pd.Series(np.tile([0.1, -0.1], 10)))
    assert r["slope"] == pytest.approx(3.0, abs=0.01) and r["corr"] > 0.999 and r["n"] == 20

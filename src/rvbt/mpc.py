"""What gilt and SONIA futures do around Bank of England rate decisions.

The Monetary Policy Committee (MPC) announces Bank Rate at 12:00 London time
on a Thursday, about eight times a year. This module measures moves in the
minute-by-minute panel (rvbt/data/minutes.py) over fixed clock windows on
those days, with every other trading day as the comparison.

Units. SONIA moves are in basis points of interest rate on the basket (a price
fall of 0.01 is a 1bp rise in the rate). Gilt future moves are in ticks of
price (0.01 points). A positive SONIA number means rates rose.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

from .data.minutes import _hhmm
from .intraday import TICK

ANNOUNCEMENT = "12:00"
LAST_BEFORE = "11:59"   # the order book one minute before the announcement
FIRST_LOOK = "12:10"    # end of the initial reaction
CLOSE_OUT = "17:00"     # end of the day's window
MORNING = "08:30"

# Emergency cuts in March 2020, not announced at noon on a scheduled day.
UNSCHEDULED = {pd.Timestamp("2020-03-11"), pd.Timestamp("2020-03-19")}


def load_decisions(path: Path) -> pd.DataFrame:
    """Decision dates from the Bank's voting-history workbook.

    One row per announcement: Bank Rate after it, the change in basis points,
    and how many members voted for a different rate from the one chosen.
    """
    import openpyxl

    sheet = openpyxl.load_workbook(path, read_only=True, data_only=True)["Bank Rate Decisions"]
    rows = []
    for row in sheet.iter_rows(values_only=True):
        if isinstance(row[1], dt.datetime) and isinstance(row[2], (int, float)):
            votes = [v for v in row[3:] if isinstance(v, (int, float))]
            rows.append({"date": pd.Timestamp(row[1]), "bank_rate": row[2] * 100,
                         "dissent": sum(abs(v - row[2]) > 1e-9 for v in votes), "voters": len(votes)})
    out = pd.DataFrame(rows).set_index("date").sort_index()
    out["change_bp"] = (out["bank_rate"].diff() * 100).round(1)
    out["decision"] = np.select([out["change_bp"] > 0, out["change_bp"] < 0], ["hike", "cut"], "hold")
    out["scheduled"] = ~out.index.isin(UNSCHEDULED)
    return out


class MinuteGrid:
    """The panel as date x minute tables, so a window is a column lookup.

    A quote missing at a minute is taken from up to ``tolerance`` minutes
    earlier on the same day, never from later.
    """

    def __init__(self, panel: pd.DataFrame, tolerance: int = 5):
        def table(values: pd.Series) -> pd.DataFrame:
            wide = panel.assign(v=values).pivot(index="date", columns="minute", values="v")
            wide = wide.reindex(columns=range(_hhmm("07:00"), _hhmm("18:30") + 1))  # a fixed clock grid
            return wide.ffill(axis=1, limit=tolerance)

        self.gilt = table((panel["g_bid"] + panel["g_ask"]) / 2)
        self.sonia = table((panel["s_bid"] + panel["s_ask"]) / 2)
        self.gilt_half = table((panel["g_ask"] - panel["g_bid"]) / 2)
        self.sonia_half = table((panel["s_ask"] - panel["s_bid"]) / 2)
        self.dates = self.gilt.index

    def moves(self, start: str, end: str) -> pd.DataFrame:
        """Move from ``start`` to ``end`` on every day: SONIA in bp of rate, gilt in ticks."""
        a, b = _hhmm(start), _hhmm(end)
        return pd.DataFrame({"sonia_bp": -(self.sonia[b] - self.sonia[a]) * 100,
                             "gilt_ticks": (self.gilt[b] - self.gilt[a]) / TICK})

    def spreads(self, at: str) -> pd.DataFrame:
        """Quoted bid-offer at one minute: SONIA basket in bp, gilt future in ticks."""
        m = _hhmm(at)
        return pd.DataFrame({"sonia_bp": self.sonia_half[m] * 2 * 100, "gilt_ticks": self.gilt_half[m] * 2 / TICK})

    def follow(self, signal_start: str, signal_end: str, exit_at: str, lag: int = 1) -> pd.DataFrame:
        """Trade in the direction of the move from ``signal_start`` to ``signal_end``, until ``exit_at``.

        The decision at ``signal_end`` trades ``lag`` minutes later, and so does
        the exit. Each instrument is traded on its own and pays half its quoted
        bid-offer on the way in and again on the way out.
        """
        s0, s1, x = _hhmm(signal_start), _hhmm(signal_end), _hhmm(exit_at)
        out = {}
        for name, price, half, unit in [("sonia_bp", -self.sonia, self.sonia_half, 0.01),
                                        ("gilt_ticks", self.gilt, self.gilt_half, TICK)]:
            direction = np.sign(price[s1] - price[s0])
            gross = direction * (price[x + lag] - price[s1 + lag]) / unit
            cost = (half[s1 + lag] + half[x + lag]) / unit * (direction != 0)
            out[name] = pd.DataFrame({"direction": direction, "gross": gross, "cost": cost, "net": gross - cost})
        return pd.concat(out, axis=1)


def slope(x: pd.Series, y: pd.Series) -> dict[str, float]:
    """Regress y on x with an intercept: slope, its t-statistic, and the correlation."""
    both = pd.concat([x, y], axis=1).dropna()
    n = len(both)
    if n < 5:
        return {"n": n, "slope": np.nan, "t_stat": np.nan, "corr": np.nan}
    xv, yv = both.iloc[:, 0].values, both.iloc[:, 1].values
    design = np.column_stack([np.ones(n), xv])
    coef, *_ = np.linalg.lstsq(design, yv, rcond=None)
    resid = yv - design @ coef
    se = np.sqrt(resid @ resid / (n - 2) * np.linalg.inv(design.T @ design)[1, 1])
    return {"n": n, "slope": float(coef[1]), "t_stat": float(coef[1] / se), "corr": float(np.corrcoef(xv, yv)[0, 1])}


def mean_t(values: pd.Series) -> dict[str, float]:
    v = values.dropna()
    return {"n": len(v), "mean": float(v.mean()), "t_stat": float(v.mean() / v.std() * np.sqrt(len(v))) if len(v) > 2 else np.nan}

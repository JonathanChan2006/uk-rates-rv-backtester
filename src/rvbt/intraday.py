"""Intraday relative value: the Long Gilt future against a basket of SONIA futures.

Both prices move on news about Bank Rate. Each morning the engine estimates,
from the previous 60 days, how many points the gilt future moves per point of
the SONIA basket (the hedge ratio, beta). During the day it tracks the gap

    gap[t] = (gilt[t] - gilt[ref]) - beta * (sonia[t] - sonia[ref])

where ``ref`` is the reference minute. The gap is what a position of one gilt
future against beta units of the basket has made since then. The strategy
fades the gap when it is unusually large and closes everything before the end
of the day.

Timing. A decision made on the quotes of one minute trades on the quotes of
the next row of data. The hedge ratio for a day uses earlier days only.

Costs. Every trade crosses the quoted spread on both legs: half the gilt
bid-offer plus beta times half the basket bid-offer, taken from the data at
the minute of the trade.

Units. P&L is in gilt price points per gilt future's worth of position. One
tick is 0.01 points, worth 10 pounds on one contract.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data.minutes import _hhmm

TICK = 0.01  # Long Gilt future, in price points


@dataclass(frozen=True)
class Rules:
    reference: str = "08:30"    # the gap is measured from this minute
    first_entry: str = "09:00"  # no new position before this
    last_entry: str = "16:30"   # no new position after this
    flat_by: str = "17:30"      # every position is closed from this minute on
    entry: float = 2.0          # open when the gap exceeds this many "usual sizes"
    exit: float = 0.5           # close when it has come back inside this
    stop: float = 4.0           # give up when it exceeds this
    hedge_days: int = 60        # days of history behind the hedge ratio
    bar: int = 15               # minutes per bar when estimating the hedge ratio
    lag: int = 1                # rows between decision and trade; 0 is a diagnostic only


def _mids(day: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    return ((day["g_bid"].values + day["g_ask"].values) / 2.0,
            (day["s_bid"].values + day["s_ask"].values) / 2.0)


def bar_moments(day: pd.DataFrame, rules: Rules) -> dict[str, float]:
    """Sums over one day's bars that a regression of gilt moves on SONIA moves needs."""
    minute = day["minute"].values
    gilt, sonia = _mids(day)
    grid = np.arange(_hhmm(rules.reference), _hhmm(rules.flat_by) + 1, rules.bar)
    last = np.searchsorted(minute, grid, side="right") - 1  # last row at or before each grid minute
    fresh = (last >= 0) & (minute[np.clip(last, 0, None)] > grid - rules.bar)
    g = np.where(fresh, gilt[np.clip(last, 0, None)], np.nan)
    s = np.where(fresh, sonia[np.clip(last, 0, None)], np.nan)
    dg, ds = np.diff(g), np.diff(s)
    ok = ~np.isnan(dg) & ~np.isnan(ds)
    return {"sxx": float(ds[ok] @ ds[ok]), "sxy": float(ds[ok] @ dg[ok]),
            "syy": float(dg[ok] @ dg[ok]), "n": int(ok.sum())}


def hedge_table(panel: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Hedge ratio and usual gap size for each day, from the ``hedge_days`` days before it.

    beta   gilt points per point of the SONIA basket (regression through the origin)
    sigma  standard deviation of the gap's change over one bar, in gilt points
    """
    moments = pd.DataFrame({date: bar_moments(day, rules) for date, day in panel.groupby("date")}).T
    past = moments.rolling(rules.hedge_days, min_periods=rules.hedge_days).sum().shift(1)
    beta = past["sxy"] / past["sxx"]
    variance = (past["syy"] - 2 * beta * past["sxy"] + beta ** 2 * past["sxx"]) / past["n"]
    return pd.DataFrame({"beta": beta, "sigma": np.sqrt(variance)}).dropna()


def run(panel: pd.DataFrame, rules: Rules = Rules()) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run the strategy. Returns (trades, daily), both in gilt price points."""
    if rules.lag not in (0, 1):
        raise ValueError("lag must be 0 or 1")
    hedge = hedge_table(panel, rules)
    ref, first, last, flat = (_hhmm(t) for t in (rules.reference, rules.first_entry, rules.last_entry, rules.flat_by))
    trades, daily = [], []

    for date, day in panel[panel["minute"] >= ref].groupby("date"):
        if date not in hedge.index:
            continue
        beta, sigma = hedge.at[date, "beta"], hedge.at[date, "sigma"]
        minute, times = day["minute"].values, day["time"].tolist()
        if minute[0] > ref + rules.bar:  # no usable reference quote this morning
            continue
        gilt, sonia = _mids(day)
        cost = (day["g_ask"].values - day["g_bid"].values) / 2.0 \
            + abs(beta) * (day["s_ask"].values - day["s_bid"].values) / 2.0
        value = gilt - beta * sonia  # mid value of long one gilt future, short beta of the basket
        gap = value - value[0]
        elapsed = minute - minute[0]
        with np.errstate(divide="ignore", invalid="ignore"):
            z = gap / (sigma * np.sqrt(elapsed / rules.bar))

        held, wanted, armed, side = 0, 0, True, 0
        reason, decided, opened = "", None, None
        n = len(day)
        for k in range(n):
            if rules.lag == 1 and wanted != held:  # EXECUTE the decision made on the previous row
                held, opened = _trade(trades, date, times, minute, k, held, wanted, value, cost, z, beta,
                                      opened, decided, reason)
            # DECIDE on this row's quotes
            zk = z[k]
            if minute[k] >= flat or k == n - 1:
                if held != 0 or wanted != 0:
                    wanted, reason, decided = 0, "end of day", k
            elif held == 0 and wanted == 0:
                if not np.isnan(zk):
                    if abs(zk) < rules.entry:
                        armed = True
                    elif armed and abs(zk) < rules.stop and first <= minute[k] <= last:
                        side = 1 if zk > 0 else -1
                        wanted, reason, decided = -side, "entry", k  # fade the gap
            elif held != 0 and wanted == held and not np.isnan(zk):
                if side * zk < rules.exit:
                    wanted, reason, decided = 0, "target", k
                elif side * zk > rules.stop:
                    wanted, reason, decided, armed = 0, "stop", k, False
            if rules.lag == 0 and wanted != held:
                held, opened = _trade(trades, date, times, minute, k, held, wanted, value, cost, z, beta,
                                      opened, decided, reason)
        if held != 0:  # the last row could not be traded on with a one-row lag: close on it anyway
            _trade(trades, date, times, minute, n - 1, held, 0, value, cost, z, beta, opened, n - 1, "end of day")
        daily.append({"date": date, "beta": beta, "sigma": sigma})

    trades = pd.DataFrame(trades)
    daily = pd.DataFrame(daily).set_index("date")
    if len(trades):
        sums = trades.groupby("date")[["gross", "cost", "net"]].sum()
        daily = daily.join(sums).join(trades.groupby("date").size().rename("trades"))
    else:
        daily = daily.assign(gross=np.nan, cost=np.nan, net=np.nan, trades=np.nan)
    return trades, daily.fillna({"gross": 0.0, "cost": 0.0, "net": 0.0, "trades": 0})


def _trade(trades, date, times, minute, k, held, wanted, value, cost, z, beta, opened, decided, reason):
    """Move from ``held`` to ``wanted`` on row k. Records a round trip when a position closes."""
    if held == 0:  # opening
        return wanted, {"k": k, "decided": decided, "cost": cost[k]}
    entry = opened["k"]
    gross = held * (value[k] - value[entry])
    paid = opened["cost"] + cost[k]
    trades.append({
        "date": date, "direction": held, "beta": beta,
        "decision_time": times[opened["decided"]], "entry_time": times[entry], "exit_time": times[k],
        "z_at_decision": z[opened["decided"]], "minutes": int(minute[k] - minute[entry]),
        "gross": gross, "cost": paid, "net": gross - paid, "exit_reason": reason,
    })
    return 0, None


def summary(trades: pd.DataFrame, daily: pd.DataFrame, start=None, end=None) -> dict[str, float]:
    """Headline numbers for a period. P&L in ticks of the gilt future."""
    d = daily.loc[start:end]
    t = trades[(trades["date"] >= d.index[0]) & (trades["date"] <= d.index[-1])] if len(trades) else trades
    sharpe = lambda x: float(x.mean() / x.std() * np.sqrt(252)) if x.std() > 0 else float("nan")
    out = {
        "days": len(d), "trades": len(t),
        "gross_ticks": d["gross"].sum() / TICK, "cost_ticks": d["cost"].sum() / TICK, "net_ticks": d["net"].sum() / TICK,
        "sharpe_gross": sharpe(d["gross"]), "sharpe": sharpe(d["net"]),
    }
    if len(t):
        out |= {"hit_rate": float((t["net"] > 0).mean()), "avg_gross_ticks": t["gross"].mean() / TICK,
                "avg_cost_ticks": t["cost"].mean() / TICK, "avg_net_ticks": t["net"].mean() / TICK,
                "avg_minutes": t["minutes"].mean()}
    return out

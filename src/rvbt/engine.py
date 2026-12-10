"""The backtest engine: a daily loop that keeps the timing honest.

Pipeline, in the order industry engines arrange it:

    market data -> signal -> strategy (target position) -> execution and costs
                -> accounting (positions, P&L) -> analytics

Timing rule. On each day's close, three things happen in this order:

    1. ACCOUNT   Mark the position held since yesterday's close to today's curves.
                 (Done in one pass by ``_ledger`` once the position path is known.)
    2. EXECUTE   Carry out the order the strategy decided on YESTERDAY, at today's
                 close, and pay the bid-offer cost.
    3. DECIDE    Show the strategy today's signal; it sets tomorrow's order.

A decision made on day t therefore trades on day t+1 and first earns P&L from
t+1 to t+2. The strategy can never profit from a move it has already seen.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .curves import ZeroCurve
from .data.loaders import MarketData
from .execution import CostModel
from .instruments import one_day_return, running_carry
from .portfolio import Basket
from .signals import rolling_zscore

PARTS = ("carry", "roll", "curve")


@dataclass
class BacktestResult:
    basket: Basket
    risk_per_bp: float
    ledger: pd.DataFrame  # one row per day
    trades: pd.DataFrame  # one row per round trip

    @property
    def pnl(self) -> pd.Series:
        return self.ledger["net"]


class Backtester:
    """Runs strategies on one basket.

    risk_per_bp     money made per 1bp fall in the basket yield when direction is +1
    costs           bid-offer model
    funding_spread  extra financing cost per curve over SONIA (decimal). Gilts are
                    really financed in the repo market; with no free repo data we
                    use SONIA plus this spread, 0 by default.
    """

    def __init__(self, md: MarketData, basket: Basket, risk_per_bp: float = 10_000.0,
                 costs: CostModel | None = None, funding_spread: dict[str, float] | None = None):
        self.md = md
        self.basket = basket
        self.risk_per_bp = risk_per_bp
        self.costs = costs if costs is not None else CostModel()
        self.funding_spread = funding_spread or {}

        self.yield_bp = basket.yield_bp(md).dropna()
        self.dates = self.yield_bp.index
        self._unit_pnl, self.carry_bp = self._unit_pnl_table()
        self._unit_trade_cost = self.costs.cost(basket.legs, basket.leg_dv01(1, risk_per_bp))

    def _unit_pnl_table(self) -> tuple[pd.DataFrame, pd.Series]:
        """P&L by source, per day, of holding direction +1 at ``risk_per_bp``.

        Row t is the P&L earned from the previous date to date t. This depends
        only on market data, so it is computed once and reused for every
        strategy run on this basket.

        Also returns the running carry of direction +1 on each date: carry plus
        roll-down in bp of risk per year, from that date's curves alone.
        """
        md, dates = self.md, self.dates
        values = self.basket.leg_values(+1, self.risk_per_bp)
        curve_names = {leg.curve for leg in self.basket.legs}
        grids = {n: md.curves[n].columns.values for n in curve_names}
        rows = {n: md.curves[n].loc[dates].values for n in curve_names}
        sonia = md.sonia.loc[dates].values

        out = np.zeros((len(dates), len(PARTS)))
        carry = np.zeros(len(dates))
        prev = None
        for k in range(len(dates)):
            today = {n: ZeroCurve(grids[n], rows[n][k]) for n in curve_names}
            for leg, value in zip(self.basket.legs, values):
                spread = self.funding_spread.get(leg.curve, 0.0)
                carry[k] += value * running_carry(leg, today[leg.curve], sonia[k] + spread)
                if k > 0:
                    dt = (dates[k] - dates[k - 1]).days / 365.0
                    r = one_day_return(leg, prev[leg.curve], today[leg.curve], sonia[k - 1] + spread, dt)
                    out[k] += value * np.array([r.carry, r.roll, r.curve])
            prev = today
        return (pd.DataFrame(out, index=dates, columns=list(PARTS)),
                pd.Series(carry / self.risk_per_bp, index=dates, name="carry_bp"))

    def run(self, strategy, window: int = 60, start=None, end=None, lag: int = 1,
            smooth: int = 1, z: pd.Series | None = None) -> BacktestResult:
        """Run ``strategy`` on the rolling z-score of the basket yield.

        ``z`` replaces the rolling z-score with a signal computed elsewhere. It
        must be causal: its value on day t may use data up to day t only.

        ``smooth`` averages the basket yield over that many days before the
        z-score is taken, so one noisy observation cannot trigger a trade.

        ``lag`` is the number of days between a decision and its trade. The
        default, 1, is the honest setting. ``lag=0`` trades on the same close
        that produced the signal; it exists only to measure how much that
        unrealistic assumption would flatter the results.
        """
        if lag not in (0, 1):
            raise ValueError("lag must be 0 or 1")
        signal = self.yield_bp.rolling(smooth, min_periods=smooth).mean() if smooth > 1 else self.yield_bp
        z = rolling_zscore(signal, window) if z is None else z.reindex(self.dates)
        dates = self.dates
        if start is not None or end is not None:
            dates = dates[(dates >= pd.Timestamp(start or dates[0])) & (dates <= pd.Timestamp(end or dates[-1]))]

        strategy.reset()
        z_values = z.loc[dates].values
        carry_values = self.carry_bp.loc[dates].values

        held, order = 0, 0
        positions, orders, events = [], [], []
        for k in range(len(dates)):
            if lag == 0:  # diagnostic only: decide and trade on the same close
                order = strategy.on_close(z_values[k], carry_values[k])

            # EXECUTE: yesterday's decision trades at today's close.
            held = order

            # DECIDE: today's signal sets tomorrow's order.
            if lag == 1:
                order = strategy.on_close(z_values[k], carry_values[k])

            positions.append(held)
            orders.append(order)
            events.append(strategy.last_event)

        ledger = self._ledger(dates, np.array(positions, dtype=float))
        ledger.insert(1, "z", z_values)
        ledger["order"], ledger["event"] = orders, events
        return BacktestResult(self.basket, self.risk_per_bp, ledger,
                              _trade_table(ledger, self.risk_per_bp, lag))

    def run_schedule(self, positions: pd.Series) -> BacktestResult:
        """Hold a pre-planned position path: ``positions[t]`` is held from the close of t.

        For trades around events whose dates are announced in advance, so that
        trading on the day itself needs no forecast. Dates must be consecutive
        engine dates.
        """
        ledger = self._ledger(positions.index, positions.values.astype(float))
        ledger["order"], ledger["event"] = positions.values, ""
        return BacktestResult(self.basket, self.risk_per_bp, ledger,
                              _trade_table(ledger, self.risk_per_bp, lag=0))

    def _ledger(self, dates: pd.DatetimeIndex, held: np.ndarray) -> pd.DataFrame:
        """ACCOUNT: turn a path of positions into daily P&L and costs.

        ``held[k]`` is the position after the close of day k. Day k's P&L comes
        from the position carried in from day k-1; day k's cost from the change.
        """
        carried = np.concatenate([[0.0], held[:-1]])
        parts = self._unit_pnl.loc[dates].values * carried[:, None]
        ledger = pd.DataFrame(parts, index=dates, columns=list(PARTS))
        ledger.insert(0, "yield_bp", self.yield_bp.loc[dates].values)
        ledger["cost"] = np.abs(held - carried) * self._unit_trade_cost
        ledger["position"] = held
        ledger["gross"] = ledger[list(PARTS)].sum(axis=1)
        ledger["net"] = ledger["gross"] - ledger["cost"]
        return ledger


def _trade_table(ledger: pd.DataFrame, risk_per_bp: float, lag: int = 1) -> pd.DataFrame:
    """One row per round trip, from the day the position is opened to the day it is closed."""
    pos = ledger["position"].values
    dates = ledger.index
    rows = []
    k, n = 0, len(pos)
    while k < n:
        if pos[k] == 0:
            k += 1
            continue
        start = k
        while k < n and pos[k] == pos[start]:
            k += 1
        end = min(k, n - 1)  # the close on which the position was removed (or the last day)
        net = ledger["net"].iloc[start:end + 1].sum()
        # The order to close was decided ``lag`` days before it traded.
        reason = ledger["event"].iloc[end - lag] if k < n else "open at end"
        rows.append({
            "entry_date": dates[start], "exit_date": dates[end], "direction": int(pos[start]),
            "entry_yield_bp": ledger["yield_bp"].iloc[start], "exit_yield_bp": ledger["yield_bp"].iloc[end],
            "days": int((dates[end] - dates[start]).days), "exit_reason": reason,
            "net": net, "net_bp": net / risk_per_bp,
        })
    return pd.DataFrame(rows)

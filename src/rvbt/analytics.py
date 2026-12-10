"""Performance statistics.

P&L is reported in two units: pounds, and "bp of risk" (pounds divided by
``risk_per_bp``). The second reads as "basis points of basket yield captured" and
does not depend on the arbitrary trade size.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .engine import PARTS, BacktestResult

TRADING_DAYS = 252

REGIMES = {
    "2016-19 pre-COVID": ("2016-01-01", "2019-12-31"),
    "2020-21 COVID and QE": ("2020-01-01", "2021-12-31"),
    "2022 hikes and LDI crisis": ("2022-01-01", "2022-12-31"),
    "2023-26 QT era": ("2023-01-01", "2026-12-31"),
}


def sharpe(pnl: pd.Series) -> float:
    """Annualised mean over standard deviation of daily P&L.

    Positions are financed at an overnight rate inside the P&L, so this is already
    an excess return and no risk-free rate is subtracted.
    """
    std = pnl.std()
    return float(pnl.mean() / std * np.sqrt(TRADING_DAYS)) if std > 0 else float("nan")


def drawdown(pnl: pd.Series) -> pd.Series:
    """Distance of cumulative P&L below its running peak (zero or negative)."""
    cum = pnl.cumsum()
    return cum - cum.cummax().clip(lower=0.0)


def summary(result: BacktestResult, start=None, end=None) -> dict[str, float]:
    """Headline statistics, optionally restricted to a date range."""
    ledger = result.ledger.loc[start:end]
    trades = result.trades
    if len(trades):
        mask = pd.Series(True, index=trades.index)
        if start is not None:
            mask &= trades["entry_date"] >= pd.Timestamp(start)
        if end is not None:
            mask &= trades["entry_date"] <= pd.Timestamp(end)
        trades = trades[mask]
    risk = result.risk_per_bp
    years = len(ledger) / TRADING_DAYS

    out = {
        "years": years,
        "net_bp": ledger["net"].sum() / risk,
        "gross_bp": ledger["gross"].sum() / risk,
        "cost_bp": ledger["cost"].sum() / risk,
        "net_bp_per_year": ledger["net"].sum() / risk / years if years else np.nan,
        "sharpe": sharpe(ledger["net"]),
        "sharpe_gross": sharpe(ledger["gross"]),
        "max_drawdown_bp": drawdown(ledger["net"]).min() / risk,
        "trades": len(trades),
        "hit_rate": float((trades["net"] > 0).mean()) if len(trades) else np.nan,
        "avg_trade_bp": float(trades["net_bp"].mean()) if len(trades) else np.nan,
        "avg_days": float(trades["days"].mean()) if len(trades) else np.nan,
        "time_in_market": float((ledger["position"] != 0).mean()),
    }
    for part in PARTS:
        out[f"{part}_bp"] = ledger[part].sum() / risk
    return out


def regime_table(result: BacktestResult, regimes: dict[str, tuple[str, str]] = REGIMES) -> pd.DataFrame:
    rows = {name: summary(result, start, end) for name, (start, end) in regimes.items()}
    return pd.DataFrame(rows).T


def exit_reasons(result: BacktestResult) -> pd.DataFrame:
    """Count and average P&L of trades by how they ended."""
    if not len(result.trades):
        return pd.DataFrame()
    grouped = result.trades.groupby("exit_reason")["net_bp"]
    return pd.DataFrame({"trades": grouped.size(), "avg_bp": grouped.mean(), "total_bp": grouped.sum()})

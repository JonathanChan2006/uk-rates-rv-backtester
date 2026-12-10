"""Shared setup for the scripts: paths, the baskets studied, default parameters."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .analytics import summary
from .data.loaders import MarketData, load_market_data
from .engine import Backtester, BacktestResult
from .portfolio import Basket, butterfly, gilt_vs_ois, slope
from .strategy import ZScoreMeanReversion

ROOT = Path(__file__).resolve().parents[2]
FIGURES = ROOT / "report" / "figures"
TABLES = ROOT / "report" / "tables"

SPREAD_BASKETS = [gilt_vs_ois(2.0), gilt_vs_ois(5.0), gilt_vs_ois(10.0)]
CURVE_BASKETS = [butterfly(2.0, 5.0, 10.0), slope(2.0, 10.0)]
ALL_BASKETS = SPREAD_BASKETS + CURVE_BASKETS

# Default strategy parameters, fixed before looking at any results.
WINDOW = 60
ENTRY, EXIT, STOP, MAX_HOLD = 2.0, 0.5, 4.0, 60

# Train / test split for choosing parameters.
IN_SAMPLE = ("2016-01-01", "2021-12-31")
OUT_OF_SAMPLE = ("2022-01-01", "2026-12-31")


def market() -> MarketData:
    return load_market_data(ROOT / "data" / "processed")


def default_strategy(entry: float = ENTRY, min_carry: float | None = None) -> ZScoreMeanReversion:
    return ZScoreMeanReversion(entry=entry, exit=EXIT, stop=STOP, max_hold=MAX_HOLD, min_carry=min_carry)


def run_defaults(md: MarketData, baskets: list[Basket]) -> dict[str, BacktestResult]:
    return {b.name: Backtester(md, b).run(default_strategy(), window=WINDOW) for b in baskets}


SUMMARY_COLUMNS = {
    "net_bp": "Net P&L (bp)", "gross_bp": "Gross (bp)", "cost_bp": "Costs (bp)",
    "sharpe": "Sharpe (net)", "sharpe_gross": "Sharpe (gross)",
    "max_drawdown_bp": "Max drawdown (bp)", "trades": "Trades", "hit_rate": "Hit rate",
    "avg_trade_bp": "Avg trade (bp)", "avg_days": "Avg days held", "time_in_market": "Time in market",
}
ATTRIBUTION_COLUMNS = {
    "carry_bp": "Carry", "roll_bp": "Roll-down", "curve_bp": "Curve change",
    "gross_bp": "Gross", "cost_bp": "Costs", "net_bp": "Net",
}


def summary_frame(results: dict[str, BacktestResult], columns: dict[str, str] = SUMMARY_COLUMNS,
                  start=None, end=None) -> pd.DataFrame:
    rows = {name: summary(r, start, end) for name, r in results.items()}
    return pd.DataFrame(rows).T[list(columns)].rename(columns=columns)


def cumulative_bp(results: dict[str, BacktestResult], column: str = "net") -> pd.DataFrame:
    return pd.DataFrame({n: r.ledger[column].cumsum() / r.risk_per_bp for n, r in results.items()})


_FORMATS = {"Trades": "{:.0f}", "Hit rate": "{:.0%}", "Time in market": "{:.0%}",
            "Avg days held": "{:.0f}", "Half-life (days)": "{:.0f}", "Window": "{:.0f}",
            "Events": "{:.0f}", "Signal days skipped": "{:.0f}", "Days": "{:.0f}", "Decisions": "{:.0f}",
            "Rates rose": "{:.0%}", "Avg minutes held": "{:.0f}"}


def write_table(frame: pd.DataFrame, name: str, index_label: str = "", decimals: int = 2) -> None:
    """Save a table as CSV (full precision) and as Markdown (for the report)."""
    TABLES.mkdir(parents=True, exist_ok=True)
    frame.to_csv(TABLES / f"{name}.csv")

    def cell(col, v):
        if isinstance(v, str):
            return v
        if pd.isna(v):
            return "n/a"
        return _FORMATS.get(col, f"{{:.{decimals}f}}").format(v)

    header = [index_label, *map(str, frame.columns)]
    lines = ["| " + " | ".join(header) + " |",
             "|" + "|".join(["---"] + ["---:"] * len(frame.columns)) + "|"]
    for idx, row in frame.iterrows():
        lines.append("| " + " | ".join([str(idx), *(cell(c, v) for c, v in row.items())]) + " |")
    (TABLES / f"{name}.md").write_text("\n".join(lines) + "\n")
    print(f"  wrote report/tables/{name}.md")

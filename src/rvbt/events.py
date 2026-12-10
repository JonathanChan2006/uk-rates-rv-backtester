"""Supply events: the Bank of England's own gilt sales (QT) and purchases (QE).

When a large seller is known to be coming, dealers want a lower price to absorb
the bonds, so the affected maturities may cheapen beforehand and recover after.
A known buyer should do the reverse. Operation dates and maturity sectors are
announced in advance, so trading around them needs no forecast.

An *event* is one operation in one maturity sector on one date. Its tenor is the
average remaining maturity of the bonds actually sold or bought, weighted by cash.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .data.loaders import MarketData
from .engine import Backtester
from .execution import CostModel
from .portfolio import gilt_vs_ois

# The Bank's own maturity sectors, by remaining years to maturity.
SECTORS = [("short", 0.0, 7.0), ("medium", 7.0, 20.0), ("long", 20.0, 200.0)]
MAX_TENOR = 25.0  # the OIS curve ends at 25 years

# Direction held before and after each kind of operation (+1 profits if the
# gilt-OIS spread FALLS, i.e. if the gilt richens against OIS).
#   sale     : expect cheapening into the sale (-1), recovery after (+1)
#   purchase : expect richening into the purchase (+1), giving back after (-1)
DIRECTIONS = {"sale": {"pre": -1, "post": +1}, "purchase": {"pre": +1, "post": -1}}


def load_operations(path: Path) -> pd.DataFrame:
    """Read one results workbook: one row per bond per operation."""
    raw = pd.read_excel(path, header=None, engine="openpyxl")
    is_header = raw.apply(lambda row: row.astype(str).str.strip().eq("Operation date").any(), axis=1)
    header_row = is_header.idxmax()
    table = raw.iloc[header_row + 1:].copy()
    table.columns = [str(c).strip() for c in raw.iloc[header_row]]

    def column(prefix: str) -> pd.Series:
        return table[next(c for c in table.columns if c.startswith(prefix))]

    out = pd.DataFrame({
        "date": pd.to_datetime(column("Operation date"), errors="coerce"),
        "bond": column("Bond").astype(str).str.strip(),
        "proceeds": pd.to_numeric(column("Total allocation (proceeds"), errors="coerce"),
    }).dropna(subset=["date"])
    out = out[out["proceeds"] > 0]

    # Bond names look like UKT_0.125_300126: coupon, then maturity as ddmmyy.
    stamp = out["bond"].str.extract(r"_(\d{2})(\d{2})(\d{2})$")
    out["maturity"] = pd.to_datetime(
        {"year": 2000 + stamp[2].astype(float), "month": stamp[1].astype(float), "day": stamp[0].astype(float)},
        errors="coerce")
    out = out.dropna(subset=["maturity"])
    out["years"] = (out["maturity"] - out["date"]).dt.days / 365.25
    return out.reset_index(drop=True)


def to_events(operations: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Collapse bond-level rows into one event per date and maturity sector."""
    ops = operations.copy()
    ops["sector"] = pd.cut(ops["years"], [s[1] for s in SECTORS] + [SECTORS[-1][2]],
                           labels=[s[0] for s in SECTORS], right=False)
    ops["weighted"] = ops["years"] * ops["proceeds"]
    grouped = ops.groupby(["date", "sector"], observed=True)
    events = pd.DataFrame({
        "proceeds": grouped["proceeds"].sum(),
        "avg_years": grouped["weighted"].sum() / grouped["proceeds"].sum(),
    }).reset_index()
    # Snap to the half-year grid the curves are quoted on; cap where the OIS curve ends.
    events["tenor"] = (events["avg_years"] * 2).round() / 2
    events["tenor"] = events["tenor"].clip(1.0, MAX_TENOR)
    events["kind"] = kind
    return events.sort_values(["date", "sector"]).reset_index(drop=True)


def load_events(raw_dir: Path) -> pd.DataFrame:
    sales = to_events(load_operations(raw_dir / "apf" / "gilt-sales-time-series.xlsx"), "sale")
    buys = to_events(load_operations(raw_dir / "apf" / "gilt-purchase-operational-results.xlsx"), "purchase")
    return pd.concat([buys, sales], ignore_index=True)


class EventStudy:
    """Measures spread moves, and runs trades, around a list of events."""

    def __init__(self, md: MarketData, costs: CostModel | None = None, risk_per_bp: float = 10_000.0):
        self.md, self.costs, self.risk_per_bp = md, costs, risk_per_bp
        self._engines: dict[float, Backtester] = {}

    def engine(self, tenor: float) -> Backtester:
        if tenor not in self._engines:
            self._engines[tenor] = Backtester(self.md, gilt_vs_ois(tenor), self.risk_per_bp, self.costs)
        return self._engines[tenor]

    def usable(self, events: pd.DataFrame, margin: int) -> pd.DataFrame:
        """Events with ``margin`` business days of data on both sides."""
        keep = []
        for i, ev in events.iterrows():
            dates = self.engine(ev["tenor"]).dates
            k = dates.get_indexer([ev["date"]])[0]
            if k - margin - 1 >= 0 and k + margin < len(dates):
                keep.append(i)
        return events.loc[keep]

    def spread_paths(self, events: pd.DataFrame, before: int = 10, after: int = 10) -> pd.DataFrame:
        """Change in the gilt-OIS spread (bp) at each event's tenor, relative to the
        close of the day before the operation. Rows are events, columns are business
        days from the operation (0 = the close after it)."""
        offsets = np.arange(-before, after + 1)
        rows = {}
        for i, ev in events.iterrows():
            bt = self.engine(ev["tenor"])
            k = bt.dates.get_indexer([ev["date"]])[0]
            y = bt.yield_bp.values
            rows[i] = y[k + offsets] - y[k - 1]
        return pd.DataFrame.from_dict(rows, orient="index", columns=offsets)

    def trade(self, events: pd.DataFrame, hold: int = 3) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Run the pre- and post-operation trades for every event through the engine.

        pre  : enter ``hold`` days before, exit at the close before the operation.
        post : enter at the close before the operation, exit ``hold`` days later.

        Returns (per-event P&L in bp of risk, daily P&L in bp of risk by leg).
        """
        per_event = []
        daily = pd.DataFrame(0.0, index=self.md.dates,
                             columns=["pre_gross", "pre_net", "post_gross", "post_net"])
        for i, ev in events.iterrows():
            bt = self.engine(ev["tenor"])
            k = bt.dates.get_indexer([ev["date"]])[0]
            window = bt.dates[k - 1 - hold: k + hold]
            flat = np.zeros(len(window))
            row = {"event": i}
            for leg in ("pre", "post"):
                positions = flat.copy()
                span = slice(0, hold) if leg == "pre" else slice(hold, 2 * hold)
                positions[span] = DIRECTIONS[ev["kind"]][leg]
                ledger = bt.run_schedule(pd.Series(positions, index=window)).ledger
                for column in ("gross", "net"):
                    bp = ledger[column] / self.risk_per_bp
                    row[f"{leg}_{column}"] = bp.sum()
                    daily.loc[window, f"{leg}_{column}"] += bp.values
            per_event.append(row)
        return pd.DataFrame(per_event).set_index("event"), daily


def mean_and_tstat(values: pd.Series) -> tuple[float, float]:
    v = values.dropna()
    return float(v.mean()), float(v.mean() / (v.std() / np.sqrt(len(v)))) if len(v) > 1 else float("nan")

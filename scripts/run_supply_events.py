"""Extension 2: does known central-bank supply move the gilt-OIS spread?

Events are the Bank of England's own gilt operations, bond by bond:
  * QT sales, November 2022 onward   (supply: expect gilts to cheapen into the sale)
  * QE purchases, 2016 to 2021       (demand: expect gilts to richen into the purchase)

For each operation the gilt-OIS spread is measured at the average maturity of the
bonds actually traded. Two things are reported:
  1. The average path of the spread from 10 days before to 10 days after.
  2. A trade through the engine, with costs: one position for the 3 days before
     the operation and the opposite position for the 3 days from the close
     before it. The 3-day holding period was fixed in advance.

Usage:  python scripts/run_supply_events.py
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from rvbt import plots
from rvbt.events import DIRECTIONS, EventStudy, load_events, mean_and_tstat
from rvbt.experiments import FIGURES, ROOT, market, write_table
from rvbt.portfolio import gilt_vs_ois

HOLD = 3
BEFORE = AFTER = 10
SUBPERIODS = {
    "purchase": {"2016-19": ("2016-01-01", "2019-12-31"), "2020-21": ("2020-01-01", "2021-12-31")},
    "sale": {"Nov 2022-Jun 2024": ("2022-11-01", "2024-06-30"), "Jul 2024-2026": ("2024-07-01", "2026-12-31")},
}
LABEL = {"purchase": "QE purchases", "sale": "QT sales"}


def daily_stats(daily: pd.Series) -> tuple[float, float]:
    """Sharpe and t-statistic of a daily P&L series over the days it spans.

    Using days, not events, as the unit avoids counting several operations in
    one week (whose P&L moves together) as independent observations.
    """
    active = daily.loc[daily.ne(0).idxmax(): daily.ne(0)[::-1].idxmax()]
    t = active.mean() / (active.std() / np.sqrt(len(active)))
    return float(active.mean() / active.std() * np.sqrt(252)), float(t)


if __name__ == "__main__":
    plots.apply_style()
    md = market()
    study = EventStudy(md)
    events = load_events(ROOT / "data" / "raw")
    events = events[(events["date"] >= md.dates[0]) & (events["date"] <= md.dates[-1])]
    events = study.usable(events, margin=BEFORE)

    counts = events.groupby(["kind", "sector"], observed=True).agg(
        Events=("date", "size"), first=("date", "min"), last=("date", "max"),
        avg_years=("avg_years", "mean"), avg_size=("proceeds", "mean"))
    counts["first"] = counts["first"].dt.strftime("%b %Y")
    counts["last"] = counts["last"].dt.strftime("%b %Y")
    counts.index = [f"{LABEL[k]}, {s}" for k, s in counts.index]
    counts.columns = ["Events", "First", "Last", "Avg maturity (years)", "Avg size (£m)"]
    print(counts.to_string())
    write_table(counts, "event_counts", "Operation and sector", decimals=1)

    paths = study.spread_paths(events, BEFORE, AFTER)

    # Figure: average path of the spread around each kind of operation.
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True, gridspec_kw={"wspace": 0.1})
    for ax, kind in zip(axes, ("sale", "purchase")):
        p = paths.loc[events["kind"] == kind]
        mean, se = p.mean(), p.std() / np.sqrt(len(p))
        ax.fill_between(p.columns, mean - 1.96 * se, mean + 1.96 * se, color=plots.BLUE, alpha=0.18,
                        linewidth=0, label="95% range for the average")
        ax.plot(p.columns, mean, color=plots.BLUE, marker="o", markersize=3.5, label="average change")
        ax.axhline(0, color=plots.AXIS, linewidth=1.0, zorder=1)
        ax.axvline(-1, color=plots.INK_MUTED, linewidth=1.0, linestyle=":")
        ax.annotate("close before\nthe operation", (-1, 1.0), xycoords=("data", "axes fraction"),
                    xytext=(-5, -4), textcoords="offset points", ha="right", va="top", fontsize=8,
                    color=plots.INK_SECONDARY)
        ax.set_title(f"{LABEL[kind]} ({len(p)} operations)")
        ax.set_xlabel("business days from the operation")
        ax.set_xticks(range(-BEFORE, AFTER + 1, 2))
        ax.legend(loc="lower left", fontsize=9, handlelength=1.4)
    axes[0].set_ylabel("change in gilt-OIS spread, bp")
    fig.suptitle("Gilt-OIS spread at the operated maturity, relative to the close before the operation",
                 x=0.125, ha="left", fontsize=11, fontweight="bold", y=1.02)
    plots.save(fig, FIGURES / "event_paths.png")

    # Table: raw spread moves in the two windows (positive = gilts cheapen against OIS).
    rows = {}
    for kind in ("sale", "purchase"):
        groups = {"all": events["kind"] == kind}
        for sector in ("short", "medium", "long"):
            groups[sector] = (events["kind"] == kind) & (events["sector"] == sector)
        for name, mask in groups.items():
            p = paths.loc[mask]
            pre, pre_t = mean_and_tstat(-p[-1 - HOLD])            # close -4 to close -1
            day0, day0_t = mean_and_tstat(p[0])                    # close -1 to close 0
            post, post_t = mean_and_tstat(p[HOLD - 1])             # close -1 to close +2
            rows[f"{LABEL[kind]}, {name}"] = {
                "Events": len(p), f"{HOLD} days before (bp)": pre, "t": pre_t,
                "Operation day (bp)": day0, "t ": day0_t,
                f"{HOLD} days from close before (bp)": post, "t  ": post_t,
            }
    moves = pd.DataFrame(rows).T
    print(moves.round(2).to_string())
    write_table(moves, "event_moves", "Operation and sector")

    # Reference: how much does the spread move over any 3 days, events or not?
    ten_year = gilt_vs_ois(10.0).yield_bp(md).dropna().diff(HOLD)
    rows = {}
    for kind, (start, end) in {"sale": ("2022-11-01", "2026-12-31"), "purchase": ("2016-01-01", "2021-12-31")}.items():
        s = ten_year.loc[start:end]
        rows[f"All days in the {LABEL[kind]} period"] = {"Mean (bp)": s.mean(), "Std dev (bp)": s.std()}
    write_table(pd.DataFrame(rows).T, "event_baseline", f"10y spread, {HOLD}-day change")

    # Trades through the engine.
    per_event, _ = study.trade(events, HOLD)
    rows = {}
    for kind in ("sale", "purchase"):
        periods = {"all": (None, None), **SUBPERIODS[kind]}
        for period, (start, end) in periods.items():
            sub = events[(events["kind"] == kind)]
            if start:
                sub = sub[(sub["date"] >= start) & (sub["date"] <= end)]
            pe, daily = study.trade(sub, HOLD)
            for leg in ("pre", "post"):
                direction = "long gilt" if DIRECTIONS[kind][leg] > 0 else "short gilt"
                sharpe, t = daily_stats(daily[f"{leg}_net"])
                rows[f"{LABEL[kind]}, {period}, {leg} ({direction} vs OIS)"] = {
                    "Events": len(pe), "Gross per trade (bp)": pe[f"{leg}_gross"].mean(),
                    "Net per trade (bp)": pe[f"{leg}_net"].mean(),
                    "Hit rate": (pe[f"{leg}_gross"] > 0).mean(),
                    "Net total (bp)": pe[f"{leg}_net"].sum(),
                    "Sharpe (net)": sharpe, "t-stat (net, daily)": t,
                    "t-stat (gross, daily)": daily_stats(daily[f"{leg}_gross"])[1],
                }
    trades = pd.DataFrame(rows).T
    print(trades.round(2).to_string())
    write_table(trades, "event_trades", "Operation, period and trade")
    per_event.join(events).to_csv(FIGURES.parent / "tables" / "event_trades_detail.csv")

"""Robustness: do the results depend on the parameters, the period or the costs?

  1. Parameter grid over the look-back window and the entry threshold.
  2. Train / test: choose the best parameters on 2016-2021 only, then apply them
     unchanged to 2022-2026.
  3. Cost sensitivity: scale the assumed bid-offer from zero to four times.
  4. Execution timing: what a backtest that traded on the signal's own close
     would have claimed, against the honest next-day version.

Usage:  python scripts/run_sensitivity.py
"""

import matplotlib.pyplot as plt
import pandas as pd

from rvbt import plots
from rvbt.analytics import summary
from rvbt.engine import Backtester
from rvbt.execution import CostModel
from rvbt.experiments import (ALL_BASKETS, ENTRY, FIGURES, IN_SAMPLE, OUT_OF_SAMPLE, WINDOW,
                              default_strategy, market, write_table)

WINDOWS = [20, 60, 120, 250]
ENTRIES = [1.5, 2.0, 2.5]
COST_MULTIPLES = [0.0, 0.5, 1.0, 2.0, 4.0]


def grid(bt: Backtester, start=None, end=None, stat: str = "sharpe") -> pd.DataFrame:
    table = pd.DataFrame(index=WINDOWS, columns=ENTRIES, dtype=float)
    for w in WINDOWS:
        for e in ENTRIES:
            table.loc[w, e] = summary(bt.run(default_strategy(e), window=w, start=start, end=end))[stat]
    return table


if __name__ == "__main__":
    plots.apply_style()
    md = market()
    engines = {b.name: Backtester(md, b) for b in ALL_BASKETS}

    # 1. Parameter grid, full sample.
    full = {name: grid(bt) for name, bt in engines.items()}
    fig, axes = plt.subplots(1, len(full), figsize=(15, 3.4), gridspec_kw={"wspace": 0.25})
    for ax, (name, table) in zip(axes, full.items()):
        plots.heatmap(ax, table, name, limit=1.5, xlabel="entry threshold (sd)",
                      ylabel="window (days)" if ax is axes[0] else "")
    fig.suptitle("Net Sharpe ratio by look-back window and entry threshold, 2016-2026 "
                 "(blue = positive, red = negative)", x=0.125, ha="left", fontsize=11, fontweight="bold", y=1.06)
    plots.save(fig, FIGURES / "sensitivity_heatmap.png")
    stacked = pd.concat(full).rename_axis(["basket", "window"])
    stacked.columns = [f"entry {e:g}" for e in ENTRIES]
    stacked.index = [f"{b}, {w}-day window" for b, w in stacked.index]
    write_table(stacked, "sensitivity_grid", "Net Sharpe")
    positive = sum(int((t > 0).sum().sum()) for t in full.values())
    print(f"  {positive} of {len(full) * len(WINDOWS) * len(ENTRIES)} configurations have a positive net Sharpe")

    # 2. Train / test.
    rows = {}
    for name, bt in engines.items():
        train = grid(bt, *IN_SAMPLE)
        w, e = train.stack().idxmax()
        test = summary(bt.run(default_strategy(e), window=w, start=OUT_OF_SAMPLE[0], end=OUT_OF_SAMPLE[1]))
        base = summary(bt.run(default_strategy(ENTRY), window=WINDOW,
                              start=OUT_OF_SAMPLE[0], end=OUT_OF_SAMPLE[1]))
        rows[name] = {
            "Window": w, "Entry (sd)": e,
            "Train Sharpe 2016-21": train.loc[w, e],
            "Test Sharpe 2022-26": test["sharpe"], "Test net (bp)": test["net_bp"],
            "Default-params test Sharpe": base["sharpe"],
        }
    train_test = pd.DataFrame(rows).T
    print(train_test.round(2).to_string())
    write_table(train_test, "train_test", "Basket (best in-sample parameters)")

    # 3. Cost sensitivity at default parameters.
    rows = {}
    for basket in ALL_BASKETS:
        rows[basket.name] = {}
        for m in COST_MULTIPLES:
            bt = Backtester(md, basket, costs=CostModel().scaled(m))
            rows[basket.name][f"{m:g}x"] = summary(bt.run(default_strategy(), window=WINDOW))["net_bp_per_year"]
    costs = pd.DataFrame(rows).T
    print(costs.round(1).to_string())
    write_table(costs, "cost_sensitivity", "Net P&L, bp per year, by cost multiple", decimals=1)

    fig, ax = plt.subplots(figsize=(8.5, 4.4))
    for color, (name, row) in zip(plots.SERIES, costs.iterrows()):
        ax.plot(COST_MULTIPLES, row.values, color=color, marker="o", markersize=5, label=name)
    ax.axhline(0, color=plots.AXIS, linewidth=1.0, zorder=1)
    ax.set_xticks(COST_MULTIPLES, [f"{m:g}x" for m in COST_MULTIPLES])
    ax.set_title("Net P&L per year as assumed trading costs rise")
    ax.set_xlabel("bid-offer cost, as a multiple of the base assumption (0.5bp gilt, 0.25bp OIS per leg)")
    ax.set_ylabel("bp of risk per year")
    ax.legend(loc="lower left", fontsize=9, handlelength=1.4)
    plots.save(fig, FIGURES / "cost_sensitivity.png")

    # 4. Execution timing at default parameters. lag=0 is NOT achievable: it is here
    #    to show how large the look-ahead illusion would be on this data.
    rows = {}
    for name, bt in engines.items():
        honest = summary(bt.run(default_strategy(), window=WINDOW, lag=1))
        same_close = summary(bt.run(default_strategy(), window=WINDOW, lag=0))
        rows[name] = {
            "Day-to-day autocorrelation": bt.yield_bp.diff().autocorr(1),
            "Same-close Sharpe (not tradable)": same_close["sharpe"],
            "Same-close net (bp)": same_close["net_bp"],
            "Next-day Sharpe": honest["sharpe"],
            "Next-day net (bp)": honest["net_bp"],
        }
    timing = pd.DataFrame(rows).T
    print(timing.round(2).to_string())
    write_table(timing, "execution_timing", "Basket")

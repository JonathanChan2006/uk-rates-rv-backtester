"""Strategy A: mean reversion in the gilt-vs-OIS spread at 2y, 5y and 10y.

When the gilt yield is unusually high relative to OIS (z-score above +2), buy the
gilt and pay fixed on the OIS, DV01-neutral. When unusually low, do the reverse.

Usage:  python scripts/run_gilt_ois_mr.py
"""

import matplotlib.pyplot as plt
import pandas as pd

from rvbt import plots
from rvbt.analytics import exit_reasons, regime_table
from rvbt.experiments import (ATTRIBUTION_COLUMNS, ENTRY, EXIT, FIGURES, SPREAD_BASKETS, WINDOW,
                              cumulative_bp, market, run_defaults, summary_frame, write_table)

if __name__ == "__main__":
    plots.apply_style()
    md = market()
    results = run_defaults(md, SPREAD_BASKETS)

    table = summary_frame(results)
    print(table.round(2).to_string())
    write_table(table, "spread_summary", "Basket")
    write_table(summary_frame(results, ATTRIBUTION_COLUMNS), "spread_attribution", "Basket", decimals=1)

    regimes = pd.DataFrame({name: regime_table(r)["net_bp"] for name, r in results.items()})
    write_table(regimes, "spread_regimes", "Net P&L (bp) by period", decimals=1)

    reasons = pd.concat({name: exit_reasons(r) for name, r in results.items()})
    reasons.index = [f"{basket}, exit on {reason}" for basket, reason in reasons.index]
    reasons.columns = ["Trades", "Avg trade (bp)", "Total (bp)"]
    write_table(reasons, "spread_exit_reasons", "Basket and exit")

    for name, r in results.items():
        r.trades.to_csv(FIGURES.parent / "tables" / f"trades_{name.replace(' ', '_')}.csv", index=False)

    # Figure: cumulative P&L, before and after costs.
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True, gridspec_kw={"wspace": 0.12})
    for ax, column, title in zip(axes, ("gross", "net"), ("Before costs", "After costs")):
        frame = cumulative_bp(results, column).rename(columns=lambda c: c.replace("gilt-OIS ", ""))
        plots.line_chart(ax, frame, f"Gilt vs OIS mean reversion: {title.lower()}",
                         "cumulative P&L, bp of risk" if column == "gross" else "")
    plots.save(fig, FIGURES / "spread_pnl.png")

    # Figure: how the signal and positions look, on the 10y spread over the last three years.
    fig = plots.signal_chart(results["gilt-OIS 10y"].ledger, "10y gilt-OIS spread",
                             WINDOW, ENTRY, EXIT, start="2023-11-01")
    plots.save(fig, FIGURES / "signal_example.png")

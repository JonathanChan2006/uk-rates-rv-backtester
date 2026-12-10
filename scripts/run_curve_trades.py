"""Strategy B: curve trades on the gilt curve.

  * 2s5s10s butterfly: the 5y yield against the average of the 2y and 10y.
    Neutral to parallel moves and (roughly) to steepening, so it isolates how
    "bent" the curve is. This is the main trade.
  * 2s10s slope: the 10y yield against the 2y. Included as a contrast: the slope
    follows the interest-rate cycle and is not expected to revert over weeks.

Both use the same z-score rules as the spread strategy.

Usage:  python scripts/run_curve_trades.py
"""

import matplotlib.pyplot as plt
import pandas as pd

from rvbt import plots
from rvbt.analytics import regime_table
from rvbt.experiments import (ATTRIBUTION_COLUMNS, CURVE_BASKETS, FIGURES, cumulative_bp, market,
                              run_defaults, summary_frame, write_table)

if __name__ == "__main__":
    plots.apply_style()
    md = market()
    results = run_defaults(md, CURVE_BASKETS)

    table = summary_frame(results)
    print(table.round(2).to_string())
    write_table(table, "curve_summary", "Basket")
    write_table(summary_frame(results, ATTRIBUTION_COLUMNS), "curve_attribution", "Basket", decimals=1)

    regimes = pd.DataFrame({name: regime_table(r)["net_bp"] for name, r in results.items()})
    write_table(regimes, "curve_regimes", "Net P&L (bp) by period", decimals=1)

    for name, r in results.items():
        r.trades.to_csv(FIGURES.parent / "tables" / f"trades_{name.replace(' ', '_')}.csv", index=False)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True, gridspec_kw={"wspace": 0.12})
    short = {"gilt 2s5s10s fly": "butterfly", "gilt 2s10s slope": "slope"}
    for ax, column, title in zip(axes, ("gross", "net"), ("before costs", "after costs")):
        frame = cumulative_bp(results, column).rename(columns=short)
        plots.line_chart(ax, frame, f"Gilt curve mean reversion: {title}",
                         "cumulative P&L, bp of risk" if column == "gross" else "")
    plots.save(fig, FIGURES / "curve_pnl.png")

"""Step 2: look at the data before trading it.

Charts the gilt-vs-OIS spreads and the curve baskets, and estimates how strongly
each one mean-reverts.

Usage:  python scripts/02_explore_spreads.py
"""

import matplotlib.pyplot as plt
import pandas as pd

from rvbt import plots
from rvbt.experiments import ALL_BASKETS, CURVE_BASKETS, FIGURES, SPREAD_BASKETS, market, write_table
from rvbt.signals import half_life

if __name__ == "__main__":
    plots.apply_style()
    md = market()
    print(f"{len(md.dates)} business days, {md.dates[0].date()} to {md.dates[-1].date()}")

    # Figure: the three spreads on one axis (same unit, same scale).
    spreads = pd.DataFrame({b.name.replace("gilt-OIS ", ""): b.yield_bp(md) for b in SPREAD_BASKETS})
    fig, ax = plt.subplots(figsize=(9.5, 4.6))
    plots.line_chart(ax, spreads, "Gilt yield minus OIS rate at the same maturity", "basis points")
    plots.shade_period(ax, "2022-09-23", "2022-10-14", "LDI crisis")
    plots.save(fig, FIGURES / "spreads.png")

    # Figure: the curve baskets. Different scales, so one panel each.
    fig, axes = plt.subplots(2, 1, figsize=(9.5, 6.2), sharex=True, gridspec_kw={"hspace": 0.3})
    titles = ["2s5s10s butterfly: 5y gilt yield minus the average of 2y and 10y",
              "2s10s slope: 10y gilt yield minus 2y"]
    for ax, basket, title in zip(axes, CURVE_BASKETS, titles):
        plots.line_chart(ax, basket.yield_bp(md).to_frame(), title, "basis points", end_labels=False)
        plots.shade_period(ax, "2022-09-23", "2022-10-14", "LDI crisis")
    plots.save(fig, FIGURES / "curve_baskets.png")

    # Table: level, volatility and speed of mean reversion.
    rows = {}
    for basket in ALL_BASKETS:
        y = basket.yield_bp(md).dropna()
        hl = half_life(y)
        rows[basket.name] = {
            "Mean (bp)": y.mean(), "Std dev (bp)": y.std(), "Daily change sd (bp)": y.diff().std(),
            "60-day sd, median (bp)": y.rolling(60).std().median(),
            "Half-life (days)": hl["half_life_days"], "DF t-stat": hl["t_stat"],
        }
    table = pd.DataFrame(rows).T
    print(table.round(2).to_string())
    write_table(table, "data_summary", "Basket")

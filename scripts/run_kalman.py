"""Extension 3: a Kalman filter in place of the rolling average.

The base strategy measures how far a spread is from its 60-day average. Here
the average is replaced by the level from a Kalman filter (the "local level"
model: observed value = hidden level + noise). Two versions, both fixed before
any P&L was looked at:

  * Fitted. The filter's one free number, the ratio of level variance to noise
    variance, is estimated by maximum likelihood on 2016-2021 only. So the
    2022-2026 results use nothing from that period.
  * Slow. The ratio is set so the filter updates at the same speed as a 60-day
    average (gain 2/61). Same memory as the base strategy, different weights.

Entry, exit, stop, time-out, costs and the one-day trading lag are unchanged.

Usage:  python scripts/run_kalman.py
"""

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

from rvbt import plots
from rvbt.analytics import summary
from rvbt.engine import Backtester
from rvbt.experiments import (ALL_BASKETS, FIGURES, IN_SAMPLE, OUT_OF_SAMPLE, WINDOW,
                              default_strategy, market, write_table)
from rvbt.signals import (fit_local_level, kalman_zscore, local_level_filter, q_for_gain,
                          steady_gain)

SLOW_GAIN = 2.0 / (WINDOW + 1)
CHART_BASKET, CHART_PERIOD = "gilt-OIS 10y", ("2024-01-01", "2024-06-30")

if __name__ == "__main__":
    md = market()
    rows, fits, chart = {}, {}, None
    for basket in ALL_BASKETS:
        bt = Backtester(md, basket)
        train = bt.yield_bp.loc[IN_SAMPLE[0]:IN_SAMPLE[1]]
        fit = fit_local_level(train)
        change = bt.yield_bp.diff()
        fits[basket.name] = {
            "Level-to-noise ratio q": fit["q"], "Gain": fit["gain"],
            "Noise s.d. (bp)": fit["r"] ** 0.5,
            "Daily change autocorrelation": change.loc[IN_SAMPLE[0]:IN_SAMPLE[1]].autocorr(1),
        }
        signals = {
            "60-day average (base)": None,
            "Kalman, fitted": kalman_zscore(bt.yield_bp, fit["q"], WINDOW),
            "Kalman, slow": kalman_zscore(bt.yield_bp, q_for_gain(SLOW_GAIN), WINDOW),
        }
        gains = {"60-day average (base)": float("nan"), "Kalman, fitted": fit["gain"],
                 "Kalman, slow": steady_gain(q_for_gain(SLOW_GAIN))}
        for label, z in signals.items():
            def run(start=None, end=None, lag=1):
                return bt.run(default_strategy(), window=WINDOW, z=z, start=start, end=end, lag=lag)
            full = summary(run())
            rows[f"{basket.name}, {label}"] = {
                "Gain": gains[label], "Trades": full["trades"], "Avg days held": full["avg_days"],
                "Gross (bp)": full["gross_bp"], "Costs (bp)": full["cost_bp"], "Net (bp)": full["net_bp"],
                "Sharpe 2016-26": full["sharpe"],
                "Sharpe 2016-21": summary(run(*IN_SAMPLE))["sharpe"],
                "Sharpe 2022-26": summary(run(*OUT_OF_SAMPLE))["sharpe"],
                "Sharpe if traded same close": summary(run(lag=0))["sharpe"],
            }
        if basket.name == CHART_BASKET:
            chart = pd.DataFrame({
                "Spread": bt.yield_bp,
                "60-day average": bt.yield_bp.rolling(WINDOW).mean(),
                "Kalman, fitted": local_level_filter(bt.yield_bp, fit["q"])["level"],
                "Kalman, slow": local_level_filter(bt.yield_bp, q_for_gain(SLOW_GAIN))["level"],
            }).loc[CHART_PERIOD[0]:CHART_PERIOD[1]]

    fit_table = pd.DataFrame(fits).T
    print(fit_table.round(3).to_string())
    write_table(fit_table, "kalman_fit", "Basket")

    table = pd.DataFrame(rows).T
    print(table.round(2).to_string())
    write_table(table, "kalman_variants", "Basket and average")

    plots.apply_style()
    fig, ax = plt.subplots(figsize=(10, 4.6))
    plots.line_chart(ax, chart, f"{CHART_BASKET}: three estimates of the average, first half of 2024",
                     "Spread (bp)", colors=[plots.INK_MUTED, plots.SERIES[0], plots.SERIES[1], plots.SERIES[2]],
                     zero_line=False, end_labels=False)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    plots.save(fig, FIGURES / "kalman_levels.png")

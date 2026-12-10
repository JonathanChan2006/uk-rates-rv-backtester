"""Extension 1: two changes a trading desk would make to the basic signal.

  * Smoothing. The z-score is taken on a 5-day average of the basket yield, so a
    single noisy observation cannot trigger a trade.
  * Carry filter. A trade is opened only if holding it earns carry plus
    roll-down that is not negative: never pay to wait.

Both settings were fixed in advance (5 days; zero minimum carry) and no other
parameter is changed from the base strategy. Results are shown for the whole
sample and for the 2016-2021 and 2022-2026 halves.

Usage:  python scripts/run_signal_variants.py
"""

import pandas as pd

from rvbt.analytics import summary
from rvbt.engine import Backtester
from rvbt.experiments import (ALL_BASKETS, IN_SAMPLE, OUT_OF_SAMPLE, WINDOW, default_strategy,
                              market, write_table)

SMOOTH_DAYS = 5
VARIANTS = {
    "base": dict(smooth=1, min_carry=None),
    "smoothed": dict(smooth=SMOOTH_DAYS, min_carry=None),
    "carry filter": dict(smooth=1, min_carry=0.0),
    "smoothed + carry filter": dict(smooth=SMOOTH_DAYS, min_carry=0.0),
}

if __name__ == "__main__":
    md = market()
    rows = {}
    for basket in ALL_BASKETS:
        bt = Backtester(md, basket)
        for label, v in VARIANTS.items():
            def run(start=None, end=None):
                return bt.run(default_strategy(min_carry=v["min_carry"]), window=WINDOW,
                              smooth=v["smooth"], start=start, end=end)
            full_run = run()
            full = summary(full_run)
            rows[f"{basket.name}, {label}"] = {
                "Trades": full["trades"],
                "Signal days skipped": int((full_run.ledger["event"] == "skipped: carry").sum()),
                "Gross (bp)": full["gross_bp"], "Net (bp)": full["net_bp"],
                "Sharpe 2016-26": full["sharpe"],
                "Sharpe 2016-21": summary(run(*IN_SAMPLE))["sharpe"],
                "Sharpe 2022-26": summary(run(*OUT_OF_SAMPLE))["sharpe"],
            }
    table = pd.DataFrame(rows).T
    print(table.round(2).to_string())
    write_table(table, "signal_variants", "Basket and signal")

    positive = table[(table["Sharpe 2016-21"] > 0) & (table["Sharpe 2022-26"] > 0)]
    print(f"  variants positive in both halves: {len(positive)} of {len(table)}")

"""Extension 4: intraday relative value, Long Gilt future against SONIA futures.

Rules (rvbt/intraday.py, class Rules) were fixed before any P&L was computed:

  * Hedge: gilt points per point of a basket of four quarterly SONIA futures
    one to two years out, from 15-minute moves over the previous 60 days.
  * Signal: the gap opened since 08:30 between the gilt future and its hedge,
    divided by its usual size for that time of day. Enter beyond 2, leave
    inside 0.5, stop beyond 4.
  * New positions 09:00 to 16:30 only; everything closed from 17:30.
  * A decision on one minute's quotes trades on the next minute's quotes,
    buying at the offer and selling at the bid on both legs.

2019-2022 is the build period. 2023-2026 was held back and run once.

Usage:  python scripts/run_intraday_rv.py
"""

import matplotlib.pyplot as plt
import pandas as pd

from rvbt import plots
from rvbt.experiments import FIGURES, ROOT, TABLES, write_table
from rvbt.intraday import TICK, Rules, run, summary
from rvbt.data.minutes import load_panel

PROCESSED = ROOT / "data" / "processed" / "intraday"
PERIODS = {"Build, 2019-2022": ("2019-01-01", "2022-12-31"),
           "Hold-out, 2023-2026": ("2023-01-01", "2026-12-31"),
           "Whole sample": (None, None)}
LABELS = {"days": "Days", "trades": "Trades", "gross_ticks": "Gross (ticks)", "cost_ticks": "Costs (ticks)",
          "net_ticks": "Net (ticks)", "sharpe_gross": "Sharpe (gross)", "sharpe": "Sharpe (net)",
          "hit_rate": "Hit rate", "avg_gross_ticks": "Avg gross per trade", "avg_cost_ticks": "Avg cost per trade",
          "avg_net_ticks": "Avg net per trade", "avg_minutes": "Avg minutes held"}


def period_table(trades, daily) -> pd.DataFrame:
    rows = {name: summary(trades, daily, start, end) for name, (start, end) in PERIODS.items()}
    return pd.DataFrame(rows).T[list(LABELS)].rename(columns=LABELS)


if __name__ == "__main__":
    panel = load_panel(PROCESSED)
    trades, daily = run(panel, Rules())
    trades.to_csv(TABLES / "intraday_trades.csv", index=False)

    table = period_table(trades, daily)
    print(table.round(2).T.to_string())
    headline = ["Days", "Trades", "Gross (ticks)", "Costs (ticks)", "Net (ticks)", "Sharpe (gross)", "Sharpe (net)"]
    write_table(table[headline], "intraday_summary", "Period")
    write_table(table.drop(columns=headline), "intraday_per_trade", "Period (ticks per trade)")

    by_year = {}
    for year, d in daily.groupby(daily.index.year):
        s = summary(trades, daily, str(year), str(year))
        by_year[year] = {"Trades": s["trades"], "Gross (ticks)": s["gross_ticks"], "Costs (ticks)": s["cost_ticks"],
                         "Net (ticks)": s["net_ticks"], "Sharpe (net)": s["sharpe"],
                         "Avg cost per trade": s.get("avg_cost_ticks", float("nan")), "Hedge ratio": d["beta"].mean()}
    by_year = pd.DataFrame(by_year).T
    print(by_year.round(2).to_string())
    write_table(by_year, "intraday_by_year", "Year")

    exits = trades.groupby("exit_reason").agg(Trades=("net", "size"), avg_gross=("gross", "mean"), avg_net=("net", "mean"))
    exits = exits.assign(**{"Avg gross (ticks)": exits.pop("avg_gross") / TICK, "Avg net (ticks)": exits.pop("avg_net") / TICK})
    print(exits.round(2).to_string())
    write_table(exits, "intraday_exits", "Exit")

    # Checks: the unrealistic same-minute fill, and dropping days Databento flags as degraded.
    conditions = pd.read_csv(PROCESSED / "conditions.csv", parse_dates=["date"])
    degraded = set(conditions.loc[conditions["condition"] != "available", "date"])
    clean_days = daily[~daily.index.isin(degraded)]
    same_minute = run(panel, Rules(lag=0))
    checks = {
        "As run": summary(trades, daily),
        "Excluding flagged days": summary(trades[~trades["date"].isin(degraded)], clean_days),
        "Same-minute fills (not achievable)": summary(*same_minute),
    }
    keep = ["days", "trades", "gross_ticks", "cost_ticks", "net_ticks", "sharpe_gross", "sharpe"]
    checks = pd.DataFrame(checks).T[keep].rename(columns=LABELS)
    print(checks.round(2).to_string())
    write_table(checks, "intraday_checks", "Variant")

    plots.apply_style()
    fig, ax = plt.subplots(figsize=(10, 4.6))
    cumulative = pd.DataFrame({"Before costs": daily["gross"].cumsum() / TICK, "After costs": daily["net"].cumsum() / TICK})
    plots.line_chart(ax, cumulative, "Intraday gilt future vs SONIA futures: cumulative P&L",
                     "Ticks of the gilt future", colors=[plots.SERIES[0], plots.SERIES[1]])
    plots.shade_period(ax, PERIODS["Hold-out, 2023-2026"][0], str(daily.index[-1].date()), "hold-out")
    plots.save(fig, FIGURES / "intraday_pnl.png")

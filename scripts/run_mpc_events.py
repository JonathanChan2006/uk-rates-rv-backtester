"""Extension 5: gilt and SONIA futures around Bank of England rate decisions.

The MPC announces Bank Rate at 12:00 London time. Using the minute panel,
this script asks four questions. The windows and the trade were fixed before
any result was computed (rvbt/mpc.py):

  1. How big is the move at the announcement, against an ordinary day?
  2. What happens to the bid-offer spread around it?
  3. Does the first ten minutes' move (11:59 to 12:10) continue or reverse
     over the rest of the day (12:10 to 17:00)?
  4. Does following the first move, paying the quoted spread, make money?
     Decide at 12:10, trade at 12:11, close at 17:01. Every scheduled
     decision is traded; there is no threshold to tune.

The two emergency cuts of March 2020 are excluded. 2019-2022 is the build
period; 2023-2026 was held back.

Usage:  python scripts/run_mpc_events.py
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from rvbt import plots
from rvbt.data.minutes import _hhmm, load_panel
from rvbt.experiments import FIGURES, ROOT, TABLES, write_table
from rvbt.mpc import (CLOSE_OUT, FIRST_LOOK, LAST_BEFORE, MORNING, MinuteGrid, load_decisions, mean_t,
                      slope)

PERIODS = {"2019-2022": ("2019-01-01", "2022-12-31"), "2023-2026": ("2023-01-01", "2026-12-31"),
           "All": ("2019-01-01", "2026-12-31")}
NAMES = {"sonia_bp": "SONIA basket (bp)", "gilt_ticks": "Gilt future (ticks)"}

if __name__ == "__main__":
    grid = MinuteGrid(load_panel(ROOT / "data" / "processed" / "intraday"))
    decisions = load_decisions(ROOT / "data" / "raw" / "mpc" / "mpcvoting.xlsx").loc["2019":]
    events = decisions.index[decisions["scheduled"] & decisions.index.isin(grid.dates)]
    others = grid.dates.difference(decisions.index)
    counts = decisions.loc[events, "decision"].value_counts()
    print(f"scheduled decisions with data: {len(events)} ({counts.to_dict()}); other days: {len(others)}")
    write_table(pd.DataFrame({"Decisions": counts.reindex(["hike", "hold", "cut"])}), "mpc_counts", "Outcome")

    # 1. Size of the move in each window.
    windows = {"Morning, 08:30-11:59": (MORNING, LAST_BEFORE), "Announcement, 11:59-12:10": (LAST_BEFORE, FIRST_LOOK),
               "Afternoon, 12:10-17:00": (FIRST_LOOK, CLOSE_OUT)}
    rows = {}
    for label, (a, b) in windows.items():
        m = grid.moves(a, b).abs()
        for col, name in NAMES.items():
            on, off = m.loc[events, col].mean(), m.loc[others, col].mean()
            rows[f"{label}, {name}"] = {"Decision days": on, "Other days": off, "Ratio": on / off}
    size = pd.DataFrame(rows).T
    print(size.round(2).to_string())
    write_table(size, "mpc_move_size", "Window (average absolute move)")

    # 1b. The announcement move by outcome, and how much of it reaches the gilt future.
    first = grid.moves(LAST_BEFORE, FIRST_LOOK)
    rows = {}
    for outcome in ["hike", "hold", "cut"]:
        days = events[decisions.loc[events, "decision"] == outcome]
        f = first.loc[days].dropna()
        rows[outcome] = {"Decisions": len(f), "SONIA, avg absolute (bp)": f["sonia_bp"].abs().mean(),
                         "SONIA, avg signed (bp)": f["sonia_bp"].mean(),
                         "Gilt, avg absolute (ticks)": f["gilt_ticks"].abs().mean(),
                         "Rates rose": float((f["sonia_bp"] > 0).mean())}
    by_outcome = pd.DataFrame(rows).T
    print(by_outcome.round(2).to_string())
    write_table(by_outcome, "mpc_by_outcome", "Outcome")

    rows = {}
    for label, days in [("Decision days, 11:59-12:10", events), ("Other days, 11:59-12:10", others)]:
        r = slope(first.loc[days, "sonia_bp"], -first.loc[days, "gilt_ticks"])
        rows[label] = {"Days": r["n"], "Gilt ticks per bp of SONIA": r["slope"], "t-stat": r["t_stat"],
                       "Correlation": r["corr"]}
    passthrough = pd.DataFrame(rows).T
    print(passthrough.round(2).to_string())
    write_table(passthrough, "mpc_passthrough", "Window")

    # 2. Bid-offer spread around noon.
    rows = {}
    for at in ["11:30", "11:59", "12:01", "12:05", "12:10", "12:30"]:
        s = grid.spreads(at)
        rows[at] = {f"{name}, decision days": s.loc[events, col].mean() for col, name in NAMES.items()} | \
                   {f"{name}, other days": s.loc[others, col].mean() for col, name in NAMES.items()}
    spreads = pd.DataFrame(rows).T
    print(spreads.round(2).to_string())
    write_table(spreads, "mpc_spreads", "Time (average quoted bid-offer)")

    # 3. Continuation or reversal.
    later = grid.moves(FIRST_LOOK, CLOSE_OUT)
    rows = {}
    for col, name in NAMES.items():
        for period, (a, b) in PERIODS.items():
            days = events[(events >= a) & (events <= b)]
            r = slope(first.loc[days, col], later.loc[days, col])
            rows[f"{name}, decision days, {period}"] = {"Days": r["n"], "Slope": r["slope"], "t-stat": r["t_stat"],
                                                       "Correlation": r["corr"]}
        r = slope(first.loc[others, col], later.loc[others, col])
        rows[f"{name}, other days, All"] = {"Days": r["n"], "Slope": r["slope"], "t-stat": r["t_stat"],
                                            "Correlation": r["corr"]}
    continuation = pd.DataFrame(rows).T
    print(continuation.round(2).to_string())
    write_table(continuation, "mpc_continuation", "Later move regressed on first move")

    # 4. Follow the first move, paying the quoted spread.
    trade = grid.follow(LAST_BEFORE, FIRST_LOOK, CLOSE_OUT)
    same_minute = grid.follow(LAST_BEFORE, FIRST_LOOK, CLOSE_OUT, lag=0)
    rows = {}
    for col, name in NAMES.items():
        for period, (a, b) in PERIODS.items():
            days = events[(events >= a) & (events <= b)]
            t = trade[col].loc[days]
            t = t[t["direction"] != 0].dropna()
            net = mean_t(t["net"])
            rows[f"{name}, {period}"] = {"Trades": net["n"], "Avg gross": t["gross"].mean(), "Avg cost": t["cost"].mean(),
                                         "t-stat (gross)": mean_t(t["gross"])["t_stat"],
                                         "Avg net": net["mean"], "t-stat (net)": net["t_stat"],
                                         "Hit rate": float((t["net"] > 0).mean()),
                                         "Avg gross, same-minute fill": same_minute[col].loc[t.index, "gross"].mean()}
    trades = pd.DataFrame(rows).T
    print(trades.round(2).to_string())
    write_table(trades, "mpc_trade", "Follow the first move")
    detail = pd.concat([decisions.loc[events, ["bank_rate", "change_bp", "decision", "dissent"]],
                        first.loc[events].add_prefix("first_"), later.loc[events].add_prefix("later_")], axis=1)
    detail.to_csv(TABLES / "mpc_events_detail.csv")

    # Figures.
    plots.apply_style()
    base = _hhmm(LAST_BEFORE)
    minutes = np.arange(_hhmm("11:00"), _hhmm(CLOSE_OUT) + 1)
    path = -(grid.sonia[minutes].sub(grid.sonia[base], axis=0)) * 100
    frame = pd.DataFrame({"Decision days": path.loc[events].abs().mean(), "Other days": path.loc[others].abs().mean()})
    frame.index = (frame.index - _hhmm("12:00")) / 60.0
    fig, ax = plt.subplots(figsize=(10, 4.6))
    for color, name in zip([plots.SERIES[0], plots.INK_MUTED], frame.columns):
        ax.plot(frame.index, frame[name], color=color, label=name)
    ax.axvline(0, color=plots.AXIS, linewidth=1.0)
    ax.set_title("SONIA basket: average absolute move from 11:59")
    ax.set_xlabel("Hours from the 12:00 announcement")
    ax.set_ylabel("Basis points")
    ax.legend(loc="upper left", ncols=2, fontsize=9)
    plots.save(fig, FIGURES / "mpc_paths.png")

    fig, ax = plt.subplots(figsize=(6.4, 5.2))
    early = events[events <= PERIODS["2019-2022"][1]]
    late = events[events >= PERIODS["2023-2026"][0]]
    for days, color, label in [(early, plots.SERIES[0], "2019-2022"), (late, plots.SERIES[1], "2023-2026")]:
        ax.scatter(first.loc[days, "sonia_bp"], later.loc[days, "sonia_bp"], s=36, color=color, label=label,
                   edgecolor="white", linewidth=0.8, zorder=3)
    ax.axhline(0, color=plots.AXIS, linewidth=1.0)
    ax.axvline(0, color=plots.AXIS, linewidth=1.0)
    ax.set_title("SONIA basket on decision days")
    ax.set_xlabel("First move, 11:59 to 12:10 (bp)")
    ax.set_ylabel("Later move, 12:10 to 17:00 (bp)")
    ax.legend(loc="upper left", fontsize=9)
    plots.save(fig, FIGURES / "mpc_scatter.png")

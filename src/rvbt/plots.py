"""Chart helpers. One style for every figure in the report."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"

# Fixed order: a series keeps its colour in every chart it appears in.
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
BLUE, ORANGE, RED = "#2a78d6", "#eb6834", "#e34948"
DIVERGING = LinearSegmentedColormap.from_list("red_gray_blue", [RED, "#f0efec", BLUE])


def apply_style() -> None:
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 10, "text.color": INK,
        "axes.edgecolor": AXIS, "axes.labelcolor": INK_SECONDARY, "axes.titlesize": 11,
        "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlepad": 10,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
        "xtick.color": INK_MUTED, "ytick.color": INK_MUTED,
        "xtick.labelcolor": INK_SECONDARY, "ytick.labelcolor": INK_SECONDARY,
        "ytick.major.size": 0, "lines.linewidth": 1.6, "lines.solid_capstyle": "round",
        "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 170,
    })


def _date_axis(ax) -> None:
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.margins(x=0.01)


def line_chart(ax, frame: pd.DataFrame, title: str, ylabel: str, colors=None,
               zero_line: bool = True, end_labels: bool = True) -> None:
    """Time-series lines on one axis, with a legend and a label at each line's end."""
    colors = colors or SERIES
    for color, name in zip(colors, frame.columns):
        s = frame[name].dropna()
        ax.plot(s.index, s.values, color=color, label=name)
    if end_labels:
        # Label each line at its end, nudging labels apart where lines finish close together.
        min_gap = 0.06 * (frame.max().max() - frame.min().min())
        placed = float("-inf")
        for name in frame.iloc[-1].sort_values().index:
            s = frame[name].dropna()
            placed = max(s.values[-1], placed + min_gap)
            ax.annotate(name, (s.index[-1], placed), xytext=(6, 0), textcoords="offset points",
                        va="center", fontsize=9, color=INK_SECONDARY)
    if zero_line:
        ax.axhline(0, color=AXIS, linewidth=1.0, zorder=1)
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    _date_axis(ax)
    if len(frame.columns) > 1:
        ax.legend(loc="upper left", ncols=len(frame.columns), fontsize=9, handlelength=1.4,
                  bbox_to_anchor=(0, 1.0), borderaxespad=0.2)


def shade_period(ax, start: str, end: str, label: str) -> None:
    """Mark a date range with a light band and a small caption at the top."""
    ax.axvspan(pd.Timestamp(start), pd.Timestamp(end), color=INK_MUTED, alpha=0.13, linewidth=0)
    ax.annotate(label, (pd.Timestamp(start), 1.0), xycoords=("data", "axes fraction"),
                xytext=(-4, -3), textcoords="offset points", va="top", ha="right", fontsize=8,
                color=INK_SECONDARY)


def heatmap(ax, table: pd.DataFrame, title: str, limit: float, xlabel: str, ylabel: str, fmt="{:+.2f}"):
    """Grid of values coloured red (negative) through gray (zero) to blue (positive)."""
    image = ax.imshow(table.values, cmap=DIVERGING, vmin=-limit, vmax=limit, aspect="auto")
    ax.set_xticks(range(table.shape[1]), [str(c) for c in table.columns])
    ax.set_yticks(range(table.shape[0]), [str(i) for i in table.index])
    for i in range(table.shape[0]):
        for j in range(table.shape[1]):
            v = table.values[i, j]
            if not np.isnan(v):
                ax.text(j, i, fmt.format(v), ha="center", va="center", fontsize=9, color=INK)
    # White gaps between cells instead of grid lines.
    ax.set_xticks(np.arange(-0.5, table.shape[1]), minor=True)
    ax.set_yticks(np.arange(-0.5, table.shape[0]), minor=True)
    ax.grid(False)
    ax.grid(which="minor", color=SURFACE, linewidth=2)
    ax.tick_params(which="both", length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title(title, fontsize=10)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    return image


def signal_chart(ledger: pd.DataFrame, name: str, window: int, entry: float, exit_: float, start: str):
    """Two panels: the basket yield with its rolling band, and the z-score with thresholds.

    Shading shows when a position was held: blue for direction +1, orange for -1.
    """
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(9.5, 6.2), sharex=True,
                                      gridspec_kw={"height_ratios": [3, 2], "hspace": 0.22})
    mean = ledger["yield_bp"].rolling(window).mean().loc[start:]
    std = ledger["yield_bp"].rolling(window).std().loc[start:]
    ledger = ledger.loc[start:]
    y = ledger["yield_bp"]
    top.fill_between(y.index, (mean - entry * std).values, (mean + entry * std).values,
                     color=INK_MUTED, alpha=0.15, linewidth=0, label=f"rolling mean ± {entry:g} sd")
    top.plot(mean.index, mean.values, color=INK_MUTED, linewidth=1.0, label=f"{window}-day mean")
    top.plot(y.index, y.values, color=BLUE, label=name)
    top.set_title(f"{name}: yield against its {window}-day band")
    top.set_ylabel("basis points")
    top.legend(loc="upper left", ncols=3, fontsize=9, handlelength=1.4)

    z = ledger["z"]
    bottom.plot(z.index, z.values, color=BLUE)
    for level, style in ((entry, "-"), (-entry, "-"), (exit_, ":"), (-exit_, ":")):
        bottom.axhline(level, color=INK_MUTED, linewidth=1.0, linestyle=style)
    for level, text in ((entry, "entry"), (exit_, "exit"), (-exit_, "exit"), (-entry, "entry")):
        bottom.annotate(text, (1.0, level), xycoords=("axes fraction", "data"), xytext=(5, 0),
                        textcoords="offset points", va="center", fontsize=8, color=INK_SECONDARY)
    bottom.set_title("z-score. Shading: position held (blue = positioned for yield to fall, "
                     "orange = to rise)", fontsize=10)
    bottom.set_ylabel("standard deviations")

    pos = ledger["position"]
    for direction, color in ((1, BLUE), (-1, ORANGE)):
        for ax in (top, bottom):
            ax.fill_between(pos.index, 0, 1, where=(pos == direction).values, step="post",
                            transform=ax.get_xaxis_transform(), color=color, alpha=0.16, linewidth=0)
    bottom.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
    bottom.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    bottom.margins(x=0.01)
    return fig


def save(fig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {path.relative_to(path.parents[2])}")

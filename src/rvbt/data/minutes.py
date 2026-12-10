"""Turn the raw Databento files into clean tables.

Raw: one file per month per request, with every instrument mixed together,
including calendar spreads and off-book trades.

Clean, written to data/processed/intraday/:
  {product}_quotes_{year}.parquet   one row per contract per minute: best bid
                                    and offer, and the size quoted at each
  {product}_daily.csv               one row per contract per day: volume, close
  conditions.csv                    Databento's own data-quality flag per day

A quote stamped 08:01 is the order book as it stood at 08:01:00, so it is
known at that time and can be used for a decision at that time.

Contracts are named by expiry month, "2026-12". Only outright futures are
kept, and only the central order book: the off-book publisher carries block
trades, which nobody could have traded against on screen.
"""

from __future__ import annotations

import json
import re
import warnings
from pathlib import Path

import pandas as pd

ON_SCREEN = 99  # Databento publisher id for the ICE Europe order book; 100 is off-book
PRODUCTS = {"gilt": "R", "sonia": "SO3"}
_MONTHS = {c: i + 1 for i, c in enumerate("FGHJKMNQUVXZ")}
_OUTRIGHT = re.compile(r"^(\w+)\s+FM([FGHJKMNQUVXZ])00(\d\d)!$")


def parse_contract(symbol: str) -> str | None:
    """'R   FMZ0026!' -> '2026-12'. Returns None for anything but an outright future."""
    if not isinstance(symbol, str):  # a few instruments have no symbol in the files
        return None
    m = _OUTRIGHT.match(symbol)
    return f"20{m.group(3)}-{_MONTHS[m.group(2)]:02d}" if m else None


def _read(path: Path) -> pd.DataFrame:
    import databento as db

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the library trips a pandas deprecation warning
        frame = db.DBNStore.from_file(path).to_df().reset_index()
    frame = frame[frame["publisher_id"] == ON_SCREEN]
    return frame.assign(contract=frame["symbol"].map(parse_contract)).dropna(subset=["contract"])


def read_quotes(path: Path) -> pd.DataFrame:
    """Quotes from one raw minute file.

    ``valid`` is False where the book was one-sided or crossed. Those rows are
    kept, because they say "no usable quote at this minute", which is different
    from a minute with no row at all (see ``carry_forward``).
    """
    f = _read(path)
    f = f.assign(valid=(f["bid_px_00"] > 0) & (f["ask_px_00"] > f["bid_px_00"]))
    columns = {"ts_recv": "time", "contract": "contract", "bid_px_00": "bid", "ask_px_00": "ask",
               "bid_sz_00": "bid_size", "ask_sz_00": "ask_size", "valid": "valid"}
    return f[list(columns)].rename(columns=columns).reset_index(drop=True)


def read_daily(path: Path) -> pd.DataFrame:
    f = _read(path)
    f = f.assign(date=f["ts_event"].dt.tz_localize(None).dt.normalize())
    return f[["date", "contract", "volume", "close"]].reset_index(drop=True)


def build(raw_dir: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for product in PRODUCTS:
        daily = pd.concat(read_daily(p) for p in sorted((raw_dir / f"{product}_ohlcv_1d").glob("*/*.dbn.zst")))
        daily.sort_values(["date", "contract"]).to_csv(out_dir / f"{product}_daily.csv", index=False)

        files = sorted((raw_dir / f"{product}_bbo_1m").glob("*/*.dbn.zst"))
        years = sorted({re.search(r"-(\d{4})\d{4}-", p.name).group(1) for p in files})
        for year in years:
            quotes = pd.concat(read_quotes(p) for p in files if f"-{year}" in p.name[:20])
            quotes["contract"] = quotes["contract"].astype("category")
            quotes.sort_values(["time", "contract"]).to_parquet(out_dir / f"{product}_quotes_{year}.parquet", index=False)
            print(f"  {product} {year}: {len(quotes):>10,} quotes, {quotes['valid'].mean():.1%} two-sided, "
                  f"{quotes['contract'].nunique()} contracts")

    condition_file = next((raw_dir / "gilt_bbo_1m").glob("*/condition.json"))
    conditions = pd.DataFrame(json.loads(condition_file.read_text()))[["date", "condition"]]
    conditions.to_csv(out_dir / "conditions.csv", index=False)


def load_quotes(processed: Path, product: str, years=None) -> pd.DataFrame:
    """Quotes for one product, with the time converted to London time."""
    files = sorted(processed.glob(f"{product}_quotes_*.parquet"))
    if years is not None:
        files = [p for p in files if int(p.stem[-4:]) in set(years)]
    quotes = pd.concat((pd.read_parquet(p) for p in files), ignore_index=True)
    quotes["time"] = quotes["time"].dt.tz_convert("Europe/London")
    return quotes


def load_daily(processed: Path, product: str) -> pd.DataFrame:
    return pd.read_csv(processed / f"{product}_daily.csv", parse_dates=["date"], dtype={"contract": str})


def active_contract(daily: pd.DataFrame) -> pd.Series:
    """The contract to trade on each date: the one with the most volume the day before.

    Using yesterday's volume keeps the choice free of look-ahead. Once the
    choice has moved to a later expiry it never moves back, so a single odd
    day cannot cause a round trip between contracts.
    """
    volume = daily.pivot_table(index="date", columns="contract", values="volume", aggfunc="sum").fillna(0.0)
    leader = volume.idxmax(axis=1).shift(1).dropna()
    chosen, current = [], ""
    for contract in leader:
        current = max(current, contract)  # "2026-12" strings sort by expiry
        chosen.append(current)
    return pd.Series(chosen, index=leader.index, name="contract")


# --- The panel: one row per minute with everything the intraday strategy trades ---

SESSION = ("08:00", "18:00")  # London time; the Long Gilt future's main session
SONIA_OPEN = "07:30"
SONIA_MONTHS_OUT = (12, 24)   # the SONIA basket: contracts starting more than 12 and up to 24 months ahead
MAX_CARRY = 10                # minutes a quote is carried forward when no new row arrives


def _minute_of_day(time: pd.Series) -> pd.Series:
    return time.dt.hour * 60 + time.dt.minute


def _hhmm(text: str) -> int:
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


def carry_forward(quotes: pd.DataFrame, first_minute: str, last_minute: str, limit: int = MAX_CARRY) -> pd.DataFrame:
    """Put quotes on a complete minute grid: columns (bid|ask, contract), one row per minute.

    The data has a row only for minutes in which the order book changed. With
    no row, the previous quote was still standing, so it is carried forward,
    for at most ``limit`` minutes and never across days. A row that says the
    book was one-sided is NOT filled over: it stays missing.
    """
    q = quotes.assign(bid=quotes["bid"].where(quotes["valid"], -1.0), ask=quotes["ask"].where(quotes["valid"], -1.0))
    wide = q.pivot(index="time", columns="contract", values=["bid", "ask"]).sort_index()
    days = wide.index.normalize().unique()
    lo, hi = _hhmm(first_minute) + 1, _hhmm(last_minute)
    grid = pd.DatetimeIndex([t for d in days
                             for t in pd.date_range(d + pd.Timedelta(minutes=lo), d + pd.Timedelta(minutes=hi), freq="min")])
    wide = wide.reindex(grid)
    wide = wide.groupby(wide.index.normalize()).ffill(limit=limit)
    return wide.where(wide > 0)


def sonia_basket(quotes: pd.DataFrame) -> pd.DataFrame:
    """Average bid and offer of the four quarterly contracts one to two years out.

    Which four is decided by the calendar month alone, so it is known in
    advance. A minute is kept only if all four have a two-sided quote.
    """
    contract = quotes["contract"].astype(str)
    starts = contract.str[:4].astype(int) * 12 + contract.str[5:].astype(int)
    now = quotes["time"].dt.year * 12 + quotes["time"].dt.month
    ahead = starts - now
    chosen = quotes[(ahead > SONIA_MONTHS_OUT[0]) & (ahead <= SONIA_MONTHS_OUT[1])]
    chosen = chosen.assign(contract=chosen["contract"].astype(str))
    wide = carry_forward(chosen, SONIA_OPEN, SESSION[1])
    # Contracts outside the basket in a given month have no rows that month, so
    # counting non-missing columns counts the basket's legs.
    complete = wide["bid"].notna().sum(axis=1) == 4
    return pd.DataFrame({"s_bid": wide["bid"].mean(axis=1), "s_ask": wide["ask"].mean(axis=1)})[complete]


def build_panel(processed: Path) -> None:
    """Write panel_{year}.parquet: the active gilt contract and the SONIA basket, minute by minute."""
    active = active_contract(load_daily(processed, "gilt"))
    years = sorted(int(p.stem[-4:]) for p in processed.glob("gilt_quotes_*.parquet"))
    for year in years:
        gilt = load_quotes(processed, "gilt", [year])
        gilt["date"] = gilt["time"].dt.tz_localize(None).dt.normalize()
        gilt = gilt.merge(active.rename("active").reset_index(), on="date")
        gilt = gilt[gilt["contract"].astype(str) == gilt["active"]]
        # One active contract per day, so collapse the contract level after filling.
        wide = carry_forward(gilt.assign(contract="active"), SESSION[0], SESSION[1])
        g = pd.DataFrame({"g_bid": wide["bid"]["active"], "g_ask": wide["ask"]["active"]}).dropna()

        panel = g.join(sonia_basket(load_quotes(processed, "sonia", [year])), how="inner")
        panel.index.name = "time"
        panel = panel.reset_index()
        panel.insert(1, "date", panel["time"].dt.tz_localize(None).dt.normalize())
        panel = panel.merge(active.rename("gilt_contract").reset_index(), on="date")
        panel.to_parquet(processed / f"panel_{year}.parquet", index=False)
        per_day = panel.groupby("date").size()
        print(f"  panel {year}: {len(per_day)} days, median {per_day.median():.0f} of 600 minutes with all quotes, "
              f"{(per_day < 500).sum()} days under 500")


def load_panel(processed: Path) -> pd.DataFrame:
    panel = pd.concat((pd.read_parquet(p) for p in sorted(processed.glob("panel_*.parquet"))), ignore_index=True)
    panel["time"] = panel["time"].dt.tz_convert("Europe/London")
    panel["minute"] = _minute_of_day(panel["time"])
    return panel

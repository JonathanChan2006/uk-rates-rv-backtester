"""Turn the raw Bank of England workbooks into tidy tables, and load them.

Workbook layout (checked against the downloaded files):
  * a header row whose first cell is ``years:`` followed by the maturities;
  * data rows whose first cell is a date;
  * other rows (titles, ``months:``, ``Refresh``) which we ignore;
  * holidays appear as dated rows with every rate empty.

Two sheets hold zero-coupon ("spot") rates:
  * ``3. spot, short end``  monthly maturities from 1 to 60 months
  * ``4. spot curve``       half-yearly maturities from 0.5 years upward
We merge them, so the curve has monthly points out to 5 years and half-yearly
points beyond. Rates are continuously compounded and quoted in percent.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

SPOT_SHEETS = ("3. spot, short end", "4. spot curve")

# Which raw files make up each curve. Earlier files exist but are not used.
CURVE_FILES = {
    "gilt": ("glc", ["GLC Nominal daily data_2016 to 2024.xlsx",
                     "GLC Nominal daily data_2025 to present.xlsx"]),
    "ois": ("ois", ["OIS daily data_2016 to 2024.xlsx",
                    "OIS daily data_2025 to present.xlsx"]),
}


def parse_spot_sheet(path: Path, sheet: str) -> pd.DataFrame:
    """Read one spot-rate sheet into a date x maturity (years) table, in percent."""
    raw = pd.read_excel(path, sheet_name=sheet, header=None, engine="openpyxl")
    first = raw.iloc[:, 0]

    header_rows = first[first.astype(str).str.strip() == "years:"].index
    if len(header_rows) != 1:
        raise ValueError(f"{path.name} / {sheet}: expected one 'years:' row")
    maturities = pd.to_numeric(raw.loc[header_rows[0]].iloc[1:], errors="coerce")

    is_date = first.map(lambda v: isinstance(v, (pd.Timestamp, np.datetime64)) or hasattr(v, "year"))
    data = raw.loc[is_date]
    table = data.iloc[:, 1:].apply(pd.to_numeric, errors="coerce")
    table.index = pd.to_datetime(data.iloc[:, 0])
    table.columns = maturities.round(4).values  # 0.49999998 -> 0.5

    table = table.loc[:, table.columns.notna()]
    table = table.dropna(how="all")  # holidays
    table.index.name = "date"
    return table.sort_index()


def build_curve(raw_dir: Path, name: str) -> pd.DataFrame:
    """Merge every file and both spot sheets for one curve."""
    folder, files = CURVE_FILES[name]
    pieces = []
    for fname in files:
        short, long_ = (parse_spot_sheet(raw_dir / folder / fname, s) for s in SPOT_SHEETS)
        # Where both sheets quote a maturity (0.5y, 1y, ... 5y) prefer the main curve sheet.
        merged = long_.combine_first(short)
        pieces.append(merged)
    curve = pd.concat(pieces).sort_index()
    curve = curve[~curve.index.duplicated(keep="last")]
    return curve.reindex(sorted(curve.columns), axis=1)


def build_processed(raw_dir: Path, out_dir: Path) -> None:
    """Parse all raw files and write tidy CSVs to ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in CURVE_FILES:
        curve = build_curve(raw_dir, name)
        curve.to_csv(out_dir / f"{name}_spot.csv")
        print(f"  {name}: {len(curve)} days, {curve.index[0].date()} to {curve.index[-1].date()}, "
              f"maturities {curve.columns[0]}y to {curve.columns[-1]}y")

    rates = pd.read_csv(raw_dir / "iadb" / "sonia_bankrate.csv")
    rates["date"] = pd.to_datetime(rates["DATE"], format="%d %b %Y")
    rates = rates.set_index("date").rename(columns={"IUDSOIA": "sonia", "IUDBEDR": "bank_rate"})
    rates[["sonia", "bank_rate"]].to_csv(out_dir / "sonia.csv")
    print(f"  sonia: {len(rates)} days, {rates.index[0].date()} to {rates.index[-1].date()}")


@dataclass
class MarketData:
    """Everything the engine needs, on one common set of business dates.

    curves : name -> table of zero rates (date x maturity in years), as decimals
             (0.045 means 4.5%), continuously compounded.
    sonia  : overnight SONIA fixing as a decimal. The value on date t is the rate
             earned from t to the next business day.
    """

    curves: dict[str, pd.DataFrame]
    sonia: pd.Series

    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.sonia.index

    def truncate(self, end: str | pd.Timestamp) -> "MarketData":
        """A copy holding data up to and including ``end``."""
        return MarketData({k: v.loc[:end] for k, v in self.curves.items()}, self.sonia.loc[:end])


def load_market_data(processed_dir: Path) -> MarketData:
    curves = {}
    for name in CURVE_FILES:
        table = pd.read_csv(processed_dir / f"{name}_spot.csv", index_col="date", parse_dates=True)
        table.columns = table.columns.astype(float)
        curves[name] = table / 100.0

    dates = curves["gilt"].index.intersection(curves["ois"].index)
    sonia = pd.read_csv(processed_dir / "sonia.csv", index_col="date", parse_dates=True)["sonia"] / 100.0
    sonia = sonia.reindex(dates).ffill()
    if sonia.isna().any():
        raise ValueError("SONIA missing at the start of the sample")
    return MarketData({k: v.loc[dates] for k, v in curves.items()}, sonia)

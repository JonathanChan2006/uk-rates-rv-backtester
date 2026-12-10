"""Download the raw Bank of England data used by the backtest.

Sources (all public, no login):
  * Nominal gilt yield curve, daily archive  (zip of xlsx)
  * SONIA OIS yield curve, daily archive     (zip of xlsx)
  * SONIA fixing and Bank Rate               (CSV from the Statistical Database)
  * Results of the Bank's gilt sales (QT) and purchases (QE), bond by bond (xlsx)
  * Monetary Policy Committee voting history: every decision date and Bank Rate (xlsx)

Each archive is unpacked into its own folder under data/raw/.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import requests

YIELD_CURVE_BASE = "https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves"
ARCHIVES = {
    "glc": f"{YIELD_CURVE_BASE}/glcnominalddata.zip",
    "ois": f"{YIELD_CURVE_BASE}/oisddata.zip",
}

# IUDSOIA = daily SONIA fixing, IUDBEDR = official Bank Rate.
IADB_URL = (
    "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
    "?csv.x=yes&Datefrom=01/Jan/2009&Dateto=now"
    "&SeriesCodes=IUDSOIA,IUDBEDR&CSVF=TN&UsingCodes=Y&VPD=Y"
)

# Bond-by-bond results of the Bank's own gilt operations (Asset Purchase Facility):
# QT sales since November 2022 and QE purchases before that.
APF_BASE = "https://www.bankofengland.co.uk/-/media/boe/files/markets/asset-purchase-facility"
APF_FILES = ["gilt-sales-time-series.xlsx", "gilt-purchase-operational-results.xlsx"]

MPC_VOTING_URL = ("https://www.bankofengland.co.uk/-/media/boe/files/"
                  "monetary-policy-summary-and-minutes/mpcvoting.xlsx")

# The BoE site rejects requests with no user agent. This is a generic one.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; research-script)"}


def _fetch(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, headers=HEADERS, timeout=180, stream=True) as resp:
        resp.raise_for_status()
        with open(dest, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                fh.write(chunk)


def download_all(raw_dir: Path, force: bool = False) -> None:
    """Fetch every raw file into ``raw_dir``. Skips files that already exist."""
    for name, url in ARCHIVES.items():
        folder = raw_dir / name
        zip_path = folder / f"{name}.zip"
        if force or not zip_path.exists():
            print(f"downloading {url}")
            _fetch(url, zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(folder)
        print(f"  {name}: {sorted(p.name for p in folder.glob('*.xlsx'))}")

    for fname in APF_FILES:
        path = raw_dir / "apf" / fname
        if force or not path.exists():
            print(f"downloading {fname}")
            _fetch(f"{APF_BASE}/{fname}", path)
        print(f"  apf: {fname} ({path.stat().st_size / 1024:.0f} KB)")

    mpc_path = raw_dir / "mpc" / "mpcvoting.xlsx"
    if force or not mpc_path.exists():
        print("downloading MPC voting history")
        _fetch(MPC_VOTING_URL, mpc_path)
    print(f"  mpc: {mpc_path.name} ({mpc_path.stat().st_size / 1024:.0f} KB)")

    sonia_path = raw_dir / "iadb" / "sonia_bankrate.csv"
    if force or not sonia_path.exists():
        print("downloading SONIA and Bank Rate")
        _fetch(IADB_URL, sonia_path)
    print(f"  iadb: {sonia_path.name} ({sonia_path.stat().st_size / 1024:.0f} KB)")

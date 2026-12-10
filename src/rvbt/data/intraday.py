"""Intraday futures data from Databento: what to request, and where the key lives.

Two ICE Futures Europe products, each as one-minute best bid and offer plus
daily bars (for volume, to tell which expiry is the liquid one on each day):

  * Long Gilt future, every expiry (parent symbol R.FUT).
  * Three Month SONIA future, the quarterly expiries only (March, June,
    September, December). The monthly expiries trade little and cost eight
    times as much to download.
"""

from __future__ import annotations

import os
from pathlib import Path

DATASET = "IFLL.IMPACT"  # ICE Futures Europe, financial products
START, END = "2019-01-01", "2026-11-26"  # end is exclusive

# ICE's own names: product, "FM" for a future, month letter, four-digit strike
# placeholder, two-digit year. H, M, U, Z are March, June, September, December.
SONIA_QUARTERLIES = [f"SO3 FM{month}00{year:02d}!" for year in range(19, 30) for month in "HMUZ"]

REQUESTS = [
    {"name": "gilt_bbo_1m", "symbols": ["R.FUT"], "stype_in": "parent", "schema": "bbo-1m"},
    {"name": "gilt_ohlcv_1d", "symbols": ["R.FUT"], "stype_in": "parent", "schema": "ohlcv-1d"},
    {"name": "sonia_bbo_1m", "symbols": SONIA_QUARTERLIES, "stype_in": "raw_symbol", "schema": "bbo-1m"},
    {"name": "sonia_ohlcv_1d", "symbols": SONIA_QUARTERLIES, "stype_in": "raw_symbol", "schema": "ohlcv-1d"},
]


def api_key(root: Path) -> str | None:
    """The key from the environment, else from ``root/.env``. Never printed."""
    key = os.environ.get("DATABENTO_API_KEY")
    env_file = root / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "DATABENTO_API_KEY":
                key = value.strip().strip("\"'")
    return key or None


def quote(client, request: dict) -> float:
    """What Databento would bill for one request, in US dollars."""
    return client.metadata.get_cost(dataset=DATASET, symbols=request["symbols"], stype_in=request["stype_in"],
                                    schema=request["schema"], start=START, end=END)

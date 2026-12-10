"""Ask Databento what the intraday gilt and SONIA futures history would cost.

Downloads no market data. The requests are defined in rvbt/data/intraday.py.

The API key is read from the environment variable DATABENTO_API_KEY, or from
a file named .env in the project root containing the line

    DATABENTO_API_KEY=your-key

That file is git-ignored. The key is never printed.

Usage:  python scripts/03_quote_intraday.py
"""

import sys
from pathlib import Path

from rvbt.data.intraday import DATASET, END, REQUESTS, START, api_key, quote

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    key = api_key(ROOT)
    if key is None:
        sys.exit("No API key found. Set DATABENTO_API_KEY or create .env (see the top of this file).")

    import databento as db

    client = db.Historical(key)
    available = client.metadata.get_dataset_range(dataset=DATASET)
    print(f"{DATASET} covers {available['start']} to {available['end']}")
    total = 0.0
    for request in REQUESTS:
        cost = quote(client, request)
        total += cost
        print(f"  {request['name']:16s} {START} to {END}: ${cost:,.2f}")
    print(f"  total: ${total:,.2f}")

"""Buy and download the intraday futures data from Databento.

THIS SPENDS MONEY (or account credit). Without --confirm it only prints the
quote. With --confirm it stops if the quote exceeds --max-usd.

Each request is submitted once as a Databento batch job. The job id is written
to data/raw/intraday/jobs.json before anything else happens, so running the
script again never submits, and never bills, the same request twice: it only
resumes the download.

Usage:  python scripts/04_download_intraday.py                      # quote only
        python scripts/04_download_intraday.py --confirm --max-usd 80
"""

import argparse
import json
import sys
import time
from pathlib import Path

from rvbt.data.intraday import DATASET, END, REQUESTS, START, api_key, quote

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "intraday"
JOBS_FILE = OUT / "jobs.json"

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", action="store_true", help="actually submit the paid requests")
    parser.add_argument("--max-usd", type=float, default=0.0, help="refuse if the quote is above this")
    args = parser.parse_args()

    key = api_key(ROOT)
    if key is None:
        sys.exit("No API key found. See scripts/03_quote_intraday.py.")

    import databento as db

    client = db.Historical(key)
    jobs = json.loads(JOBS_FILE.read_text()) if JOBS_FILE.exists() else {}

    todo = [r for r in REQUESTS if r["name"] not in jobs]
    quotes = {r["name"]: quote(client, r) for r in todo}
    for name, cost in quotes.items():
        print(f"  to buy: {name:16s} ${cost:,.2f}")
    total = sum(quotes.values())
    print(f"  total still to buy: ${total:,.2f}   (already submitted: {sorted(jobs) or 'none'})")

    if todo and not args.confirm:
        sys.exit("Quote only. Add --confirm --max-usd N to buy.")
    if total > args.max_usd:
        sys.exit(f"Quote ${total:,.2f} is above --max-usd {args.max_usd:,.2f}. Nothing submitted.")

    OUT.mkdir(parents=True, exist_ok=True)
    for request in todo:
        job = client.batch.submit_job(dataset=DATASET, symbols=request["symbols"], stype_in=request["stype_in"],
                                      schema=request["schema"], start=START, end=END,
                                      encoding="dbn", compression="zstd", split_duration="month")
        jobs[request["name"]] = job["id"]
        JOBS_FILE.write_text(json.dumps(jobs, indent=2))  # record before doing anything else
        print(f"  submitted {request['name']}: job {job['id']}")

    for name, job_id in jobs.items():
        folder = OUT / name
        if any(folder.rglob("*.dbn.zst")):
            print(f"  {name}: already downloaded")
            continue
        for _ in range(240):  # wait up to an hour for Databento to prepare the files
            state = client.batch.get_job_details(job_id)["state"]
            if state == "done":
                break
            print(f"  {name}: job is {state}, waiting")
            time.sleep(15)
        else:
            print(f"  {name}: not ready yet. Run this script again later; it will not be billed again.")
            continue
        files = client.batch.download(job_id, output_dir=folder)
        size = sum(f.stat().st_size for f in files) / 1e6
        print(f"  {name}: {len(files)} files, {size:,.1f} MB")

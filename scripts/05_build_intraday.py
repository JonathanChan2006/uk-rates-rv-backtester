"""Clean the raw Databento files into minute quote tables. See rvbt/data/minutes.py.

Usage:  python scripts/05_build_intraday.py [--panel-only]
"""

import sys
from pathlib import Path

from rvbt.data.minutes import build, build_panel

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    processed = ROOT / "data" / "processed" / "intraday"
    if "--panel-only" not in sys.argv:
        build(ROOT / "data" / "raw" / "intraday", processed)
    build_panel(processed)

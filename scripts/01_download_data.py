"""Step 1: download the raw data, then build the tidy tables the engine reads.

Usage:  python scripts/01_download_data.py [--force]
"""

import sys
from pathlib import Path

from rvbt.data.download import download_all

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    download_all(ROOT / "data" / "raw", force="--force" in sys.argv)

    # The loaders are imported here so the download can run on its own first.
    from rvbt.data.loaders import build_processed

    build_processed(ROOT / "data" / "raw", ROOT / "data" / "processed")

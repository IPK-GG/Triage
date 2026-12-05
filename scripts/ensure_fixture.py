"""Restore the committed evaluation fixture into data/eval.db.

The console contract tests assert exact run ids, pass rates and latency values,
so they need a frozen database rather than one regenerated per CI run. The
fixture is a gzip of `data/eval.db` produced by `python -m evalharness ladder`.

Usage:
    python scripts/ensure_fixture.py
"""

from __future__ import annotations

import gzip
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "data" / "eval.db"
SOURCE = ROOT / "tests" / "fixtures" / "eval.db.gz"


def ensure(force: bool = False) -> Path:
    if TARGET.exists() and not force:
        print(f"fixture already present: {TARGET.relative_to(ROOT)}")
        return TARGET
    if not SOURCE.exists():
        raise SystemExit(f"missing fixture: {SOURCE.relative_to(ROOT)}")
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(SOURCE, "rb") as src, TARGET.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    print(f"restored {TARGET.relative_to(ROOT)} from {SOURCE.relative_to(ROOT)}")
    return TARGET


if __name__ == "__main__":
    ensure(force="--force" in sys.argv)

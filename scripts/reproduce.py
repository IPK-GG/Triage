"""One-shot reproduction of the full ablation ladder and its reports."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evalharness.cli import main


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "replay"
    raise SystemExit(main(["ladder", "--mode", mode, "--concurrency", "8", "--calibrate"]))

"""Small, dependency-free statistics used by reports and the console.

pass@1 is a proportion over a finite task set; reporting a point estimate
without an interval invites over-reading. We use Wilson score intervals for a
single run and a paired bootstrap over cases for run-to-run deltas.
"""

from __future__ import annotations

import math
import random
from typing import Sequence


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def paired_bootstrap(
    base: Sequence[int],
    head: Sequence[int],
    *,
    iterations: int = 2000,
    seed: int = 13,
) -> tuple[float, float]:
    """95% CI for (head - base) pass-rate in percentage points.

    Resamples cases with replacement; base/head must be aligned by case.
    """
    if len(base) != len(head):
        raise ValueError("base and head must be aligned by case")
    n = len(base)
    if n == 0:
        return (0.0, 0.0)
    rng = random.Random(seed)
    diffs: list[float] = []
    for _ in range(iterations):
        head_hits = 0
        base_hits = 0
        for _ in range(n):
            index = rng.randrange(n)
            head_hits += head[index]
            base_hits += base[index]
        diffs.append((head_hits - base_hits) / n * 100.0)
    diffs.sort()
    lo = diffs[max(0, int(0.025 * iterations) - 1)]
    hi = diffs[min(iterations - 1, int(0.975 * iterations))]
    return (lo, hi)


def format_interval(lo: float, hi: float, digits: int = 1) -> str:
    return f"[{lo:.{digits}f}, {hi:.{digits}f}]"

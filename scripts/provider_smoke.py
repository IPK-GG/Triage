"""Optional live smoke against an OpenAI-compatible endpoint.

This script never runs in CI. It requires an API key and prints a cost estimate
before doing anything; `--dry-run` only estimates and never calls the provider.

Usage:
    python scripts/provider_smoke.py --dry-run
    DEEPSEEK_API_KEY=... python scripts/provider_smoke.py --limit 10
    DEEPSEEK_API_KEY=... python scripts/provider_smoke.py --limit 10 --model deepseek-chat
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evalharness.dataset import Dataset, load  # noqa: E402
from evalharness.llm import PRICING, price_for  # noqa: E402
from evalharness.runner import run  # noqa: E402

INPUT_TOKENS_PER_CASE = 4000
OUTPUT_TOKENS_PER_CASE = 800


def estimate(model: str, cases: int) -> float:
    return price_for(model, INPUT_TOKENS_PER_CASE * cases, OUTPUT_TOKENS_PER_CASE * cases)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--agent", default="baseline")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--stride", type=int, default=1, help="sample every Nth case to span families")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--mode", default="auto", choices=["record", "replay", "auto"])
    args = parser.parse_args()

    dataset = load("dataset/v1.jsonl")
    selected = dataset.cases[:: max(1, args.stride)][: args.limit]
    subset = Dataset(path=dataset.path, cases=selected, sha=dataset.sha)
    cases = len(selected)
    cost = estimate(args.model, cases)
    print(f"model       {args.model}")
    print(f"cases       {cases}")
    print(f"estimate    ~${cost:.4f} (input {INPUT_TOKENS_PER_CASE}/case, output {OUTPUT_TOKENS_PER_CASE}/case)")
    print(f"pricing     {PRICING.get(args.model, 'fallback')} per 1M tokens")
    if args.dry_run:
        print("dry-run: no provider call made")
        return 0

    import os

    key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not key:
        print("missing DEEPSEEK_API_KEY / OPENAI_API_KEY; aborting without spending money")
        return 2

    print("running live cases; this will consume tokens and incur cost")
    summary = run(
        subset,
        agent_name=args.agent,
        mode=args.mode,
        concurrency=args.concurrency,
        db_path="data/live.db",
        cassette_dir="data/live_cassettes",
        backend="openai",
        model=args.model,
        limit=cases,
    )
    print(
        f"pass@1 {summary.pass_rate:.1%} "
        f"({summary.n_pass}/{summary.n_pass + summary.n_fail}), errors={summary.n_error}"
    )
    print("note: judge calibration is for the mock model; live numbers are pass@1 only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

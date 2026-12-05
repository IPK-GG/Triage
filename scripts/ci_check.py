"""CI gate: replay the committed cassettes and assert the published numbers.

Fails loudly if a code change moves the verdicts or invalidates the calibration.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evalharness.dataset import load
from evalharness.db import Store
from evalharness.judge import calibrate
from evalharness.runner import run

EXPECTED = {"baseline": (48, 116), "fix-3-completion": (82, 116)}


def main() -> int:
    dataset = load("dataset/v1.jsonl")
    db = Path("data/ci.db")
    if db.exists():
        db.unlink()

    ids = {}
    with Store(db) as store:
        for agent, (expected_pass, expected_n) in EXPECTED.items():
            summary = run(
                dataset,
                agent_name=agent,
                mode="replay",
                concurrency=8,
                db_path=db,
                cassette_dir="cassettes",
            )
            assert summary.n_total == expected_n, (agent, summary.n_total, expected_n)
            assert summary.n_pass == expected_pass, (agent, summary.n_pass, expected_pass)
            assert summary.n_error == 0, (agent, summary.n_error)
            ids[agent] = summary.run_id
            print(f"OK {agent}: {summary.n_pass}/{summary.n_total}")

        result = calibrate(
            store=store,
            dataset=dataset,
            run_id=ids["baseline"],
            n=100,
            labels_out="data/ci_labels.jsonl",
        )
        v1 = result["versions"]["v1"]
        v2 = result["versions"]["v2"]
        assert v1["kappa"] < 0.6, v1
        assert v2["kappa"] >= 0.6, v2
        print(f"OK judge: v1 kappa={v1['kappa']} (unusable), v2 kappa={v2['kappa']} (usable)")
    print("CI OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

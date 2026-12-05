import unittest

from evalharness.dataset import Dataset, load
from evalharness.db import Store
from evalharness.runner import run
from tests.support import TmpCase


class ReplayDeterminismTest(unittest.TestCase):
    def test_record_then_replay_same_verdicts(self):
        tmp = TmpCase()
        try:
            dataset = load("dataset/v1.jsonl")
            subset = Dataset(path=dataset.path, cases=dataset.cases[:4], sha=dataset.sha)
            cassettes = tmp.sub("cassettes")

            first = run(
                subset,
                agent_name="baseline",
                mode="record",
                concurrency=2,
                db_path=tmp.file("a.db"),
                cassette_dir=cassettes,
                sandbox_root=tmp.sub("sandbox"),
            )
            self.assertEqual(first.n_error, 0)
            self.assertGreater(first.cassette["writes"], 0)

            second = run(
                subset,
                agent_name="baseline",
                mode="replay",
                concurrency=2,
                db_path=tmp.file("b.db"),
                cassette_dir=cassettes,
                sandbox_root=tmp.sub("sandbox"),
            )
            self.assertEqual(second.n_error, 0)
            self.assertEqual(second.cassette["misses"], 0)
            self.assertEqual(first.n_pass, second.n_pass)

            store_a = Store(tmp.file("a.db"))
            store_b = Store(tmp.file("b.db"))
            try:
                a = {t["case_id"]: t["status"] for t in store_a.traces_for_run(first.run_id)}
                b = {t["case_id"]: t["status"] for t in store_b.traces_for_run(second.run_id)}
                self.assertEqual(a, b)
            finally:
                store_a.close()
                store_b.close()
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()

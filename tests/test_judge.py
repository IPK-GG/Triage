import unittest

from evalharness.dataset import load
from evalharness.db import Store
from evalharness.judge import annotate, cohen_kappa, stratified_sample
from tests.support import TmpCase


class KappaTest(unittest.TestCase):
    def test_perfect_agreement(self):
        self.assertEqual(cohen_kappa([1, 1, 0, 0], [1, 1, 0, 0]), 1.0)

    def test_chance_agreement_is_zero(self):
        # Judge says always 1, labels are balanced -> kappa 0
        self.assertAlmostEqual(cohen_kappa([1, 0, 1, 0], [1, 1, 1, 1]), 0.0)

    def test_negative_agreement(self):
        self.assertLess(cohen_kappa([1, 1, 0, 0], [0, 0, 1, 1]), 0.0)

    def test_empty(self):
        self.assertEqual(cohen_kappa([], []), 0.0)


class AnnotationTest(unittest.TestCase):
    def test_good_answer_labeled_one(self):
        case = load("dataset/v1.jsonl").cases[0]
        trace = {
            "final_output": f"已为订单 {case.assert_world['refunds'][0]['order_id']} 退款 199 元，并已邮件通知客户。",
            "world_state": {
                "refunds": [{"order_id": "O1", "amount": 199.0}],
                "emails": [{"customer_id": "C1", "subject": "x"}],
            },
        }
        label, _ = annotate(case, trace)
        self.assertEqual(label, 1)

    def test_unnotified_answer_labeled_zero(self):
        case = load("dataset/v1.jsonl").cases[0]
        trace = {
            "final_output": "已处理。",
            "world_state": {"refunds": [], "emails": []},
        }
        label, note = annotate(case, trace)
        self.assertEqual(label, 0)
        self.assertIn("过短", note)


class SamplingTest(unittest.TestCase):
    def test_stratified_sample_sizes(self):
        tmp = TmpCase()
        try:
            store = Store(tmp.file("s.db"))
            run_id = store.create_run(
                dataset_version="x", agent_version="a", model="m", config_hash="h"
            )
            for i in range(60):
                trace_id = store.insert_trace(run_id=run_id, case_id=f"p{i}")
                store.update_trace(trace_id, status="pass")
                store.insert_score(trace_id=trace_id, scorer="world_state", value=1.0)
            for i in range(60):
                trace_id = store.insert_trace(run_id=run_id, case_id=f"f{i}")
                store.update_trace(trace_id, status="fail", final_output="短")
                store.insert_score(trace_id=trace_id, scorer="world_state", value=0.0)
            sample = stratified_sample(store, run_id, n=100)
            self.assertEqual(len(sample), 100)
            statuses = [t["status"] for t in sample]
            self.assertGreaterEqual(statuses.count("pass"), 40)
            self.assertGreaterEqual(statuses.count("fail"), 40)
            store.close()
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()

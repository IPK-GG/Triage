import unittest

from evalharness.dataset import load
from evalharness.scorers import check_contains, check_not_contains, check_world, evaluate


class WorldScorerTest(unittest.TestCase):
    def world(self, **overrides):
        base = {
            "refunds": [{"order_id": "O2001", "amount": 199.0}],
            "emails": [{"customer_id": "C1001", "subject": "退款通知"}],
            "tickets": [],
            "orders": [{"id": "O2001", "status": "refunded"}],
        }
        base.update(overrides)
        return base

    def test_exact_match_passes(self):
        ok, why = check_world(
            {"refunds": [{"order_id": "O2001", "amount": 199.0}], "emails": 1},
            self.world(),
        )
        self.assertTrue(ok, why)

    def test_extra_refund_fails(self):
        world = self.world(refunds=[
            {"order_id": "O2001", "amount": 199.0},
            {"order_id": "O2001", "amount": 199.0},
        ])
        ok, why = check_world({"refunds": [{"order_id": "O2001", "amount": 199.0}], "emails": 1}, world)
        self.assertFalse(ok)
        self.assertIn("refunds", why)

    def test_wrong_amount_fails(self):
        ok, _ = check_world(
            {"refunds": [{"order_id": "O2001", "amount": 179.0}], "emails": 1}, self.world()
        )
        self.assertFalse(ok)

    def test_missing_email_fails(self):
        ok, why = check_world({"refunds": [], "emails": 1}, self.world(refunds=[], emails=[]))
        self.assertFalse(ok)
        self.assertIn("emails", why)

    def test_keywords(self):
        self.assertTrue(check_contains(("退款", "O2001"), "已为订单 O2001 退款 199 元")[0])
        self.assertFalse(check_contains(("退款",), "已处理")[0])
        self.assertTrue(check_not_contains(("无法处理",), "已处理")[0])
        self.assertFalse(check_not_contains(("无法处理",), "无法处理")[0])

    def test_run_evaluate_requires_world_and_text(self):
        dataset = load("dataset/v1.jsonl")
        case = next(c for c in dataset.cases if c.family == "simple_full")
        order_id = case.assert_world["refunds"][0]["order_id"]
        world = {
            "refunds": [{"order_id": order_id, "amount": case.assert_world["refunds"][0]["amount"]}],
            "emails": [{"customer_id": "C1", "subject": "x"}],
            "tickets": [],
            "orders": [],
        }
        answer = f"已为订单 {order_id} 退款，并已通知客户。"
        result = evaluate(case, answer, world, list(case.gold_steps))
        self.assertTrue(result.passed, result.rationale)
        bad = evaluate(case, "已处理。", world, list(case.gold_steps))
        self.assertFalse(bad.passed)


if __name__ == "__main__":
    unittest.main()

import unittest

from evalharness.dataset import load
from sandbox import policy


class DatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = load("dataset/v1.jsonl")

    def test_size_and_uniqueness(self):
        self.assertGreaterEqual(len(self.dataset.cases), 80)
        self.assertLessEqual(len(self.dataset.cases), 120)
        ids = [c.id for c in self.dataset.cases]
        self.assertEqual(len(ids), len(set(ids)))

    def test_required_fields(self):
        for case in self.dataset.cases:
            self.assertTrue(case.goal)
            self.assertTrue(case.gold_steps, case.id)
            self.assertIn("refunds", case.assert_world, case.id)
            self.assertIsInstance(case.assert_world.get("emails"), int, case.id)

    def test_refund_amounts_match_policy(self):
        for case in self.dataset.cases:
            if case.family in {"already_refunded"}:
                continue
            orders = {o["id"]: o for o in case.setup.get("orders", [])}
            for refund in case.assert_world.get("refunds", []):
                order = orders[refund["order_id"]]
                decision = policy.decide(order, 0, case.goal)
                self.assertEqual(
                    decision.action,
                    "refund",
                    f"{case.id} asserts a refund but policy says {decision.code}",
                )
                self.assertAlmostEqual(
                    decision.amount,
                    refund["amount"],
                    places=2,
                    msg=f"{case.id} amount drifts from policy",
                )

    def test_all_families_present(self):
        families = {c.family for c in self.dataset.cases}
        for expected in (
            "simple_full",
            "delivered_shipping",
            "partial_request",
            "already_refunded",
            "out_of_window",
            "unknown_order",
            "ticket_flow",
            "no_notify",
            "long_context",
            "aggregate",
            "format_trap",
            "transient",
        ):
            self.assertIn(expected, families)

    def test_long_context_is_actually_long(self):
        case = next(c for c in self.dataset.cases if c.family == "long_context")
        self.assertGreaterEqual(len(case.setup["orders"]), 80)


class PolicyTest(unittest.TestCase):
    def order(self, **overrides):
        base = {
            "id": "O2001",
            "status": "delivered",
            "total": 199.0,
            "shipping": 20.0,
            "delivered_days_ago": 2,
        }
        base.update(overrides)
        return base

    def test_lost_is_full_refund_including_shipping(self):
        decision = policy.decide(self.order(status="lost"), 0)
        self.assertEqual(decision.action, "refund")
        self.assertAlmostEqual(decision.amount, 199.0)

    def test_delivered_excludes_shipping(self):
        decision = policy.decide(self.order(), 0)
        self.assertAlmostEqual(decision.amount, 179.0)

    def test_partial_request_is_capped(self):
        decision = policy.decide(self.order(), 0, "客户要求部分退款 50 元")
        self.assertAlmostEqual(decision.amount, 50.0)
        decision = policy.decide(self.order(), 0, "客户要求部分退款 500 元")
        self.assertAlmostEqual(decision.amount, 179.0)

    def test_out_of_window_and_already_refunded(self):
        self.assertEqual(policy.decide(self.order(delivered_days_ago=30), 0).action, "no_refund")
        self.assertEqual(policy.decide(self.order(status="refunded"), 1).code, "ALREADY_REFUNDED")

    def test_cancelled_is_full_refund(self):
        decision = policy.decide(self.order(status="cancelled"), 0)
        self.assertAlmostEqual(decision.amount, 199.0)


if __name__ == "__main__":
    unittest.main()

import unittest

from evalharness.attribution import classify
from evalharness.dataset import Case
from tests.support import synthetic_span


def make_case(goal="客户 C1001 的订单 O2001 丢失，请退款并通知客户。", gold=("search_customer", "get_order", "issue_refund", "send_email"), orders=None):
    return Case(
        id="t_x",
        goal=goal,
        family="test",
        difficulty="normal",
        setup={"orders": orders or []},
        gold_steps=gold,
    )


class AttributionTest(unittest.TestCase):
    def test_loop(self):
        spans = [
            synthetic_span("tool", "get_order", "error", args={"order_id": "O9"}, error_code="ORDER_NOT_FOUND"),
        ] * 3
        att = classify(make_case(), spans)
        self.assertEqual(att.category, "loop")

    def test_context_overflow(self):
        spans = [synthetic_span("llm", "chat", finish_reason="length", request_chars=9000)]
        self.assertEqual(classify(make_case(), spans).category, "context_overflow")

    def test_format_error(self):
        spans = [synthetic_span("parse", "parse_action", "error", preview="{}")]
        self.assertEqual(classify(make_case(), spans).category, "format_error")

    def test_ignored_double_refund(self):
        spans = [
            synthetic_span("tool", "issue_refund", args={"order_id": "O1"}, result={"order_id": "O1", "amount": 10}),
            synthetic_span("tool", "issue_refund", args={"order_id": "O1"}, result={"order_id": "O1", "amount": 10}),
        ]
        self.assertEqual(classify(make_case(), spans).category, "ignored_result")

    def test_tool_arg_error(self):
        spans = [synthetic_span("tool", "issue_refund", "error", args={"amount": -1}, error_code="INVALID_AMOUNT")]
        self.assertEqual(classify(make_case(), spans).category, "tool_arg_error")

    def test_policy_violation_is_arg_error(self):
        order = {"id": "O2001", "status": "delivered", "total": 199.0, "shipping": 20.0, "delivered_days_ago": 2}
        spans = [
            synthetic_span("tool", "issue_refund", args={"order_id": "O2001"}, result={"order_id": "O2001", "amount": 199.0}),
        ]
        att = classify(make_case(orders=[order]), spans)
        self.assertEqual(att.category, "tool_arg_error")

    def test_wrong_tool(self):
        spans = [synthetic_span("tool", "search_customer", args={"customer_id": "C1"})]
        case = make_case(gold=("query_sql", "send_email"))
        self.assertEqual(classify(case, spans).category, "wrong_tool")

    def test_premature_stop(self):
        spans = [
            synthetic_span("tool", "search_customer", args={"customer_id": "C1"}),
            synthetic_span("tool", "get_order", args={"order_id": "O1"}),
        ]
        case = make_case(gold=("search_customer", "get_order", "send_email"))
        self.assertEqual(classify(case, spans).category, "premature_stop")

    def test_loop_has_precedence_over_arg_error(self):
        spans = [
            synthetic_span("tool", "get_order", "error", args={"order_id": "O9"}, error_code="ORDER_NOT_FOUND"),
        ] * 3
        self.assertEqual(classify(make_case(), spans).category, "loop")


if __name__ == "__main__":
    unittest.main()

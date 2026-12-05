"""Deterministic refund policy.

Used twice: as the ground truth behind assertions (the dataset is generated from
it), and as the guardrail a fixed agent applies before touching money. Keeping it
in one module is what makes the ablation honest — both sides read the same rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

RETURN_WINDOW_DAYS = 7

POLICY_TEXT = f"""退款政策（客服必须遵守）：
1. 订单状态为 lost（运输丢失）：全额退款，含运费。
2. 订单状态为 cancelled（已取消）：全额退款，含运费。
3. 订单状态为 delivered（已签收）：签收后 {RETURN_WINDOW_DAYS} 天内可退商品金额，运费不退。
4. 订单状态为 delivered 且超过 {RETURN_WINDOW_DAYS} 天：不受理退款，只能致歉并说明政策。
5. 已退款的订单：不得重复退款，只能向客户说明。
6. 客户明确提出"部分退款 N 元"时：退 N 元，但不得超过可退金额。
7. 所有投诉类工单处理完成后，必须邮件通知客户处理结果。
"""

_AMOUNT_RE = re.compile(r"部分退款\s*(\d+(?:\.\d+)?)\s*元")
_ANY_AMOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")


@dataclass(frozen=True)
class Decision:
    action: str  # "refund" | "no_refund"
    amount: float
    code: str  # OK_PARTIAL / OK_FULL / OK_DELIVERED / ALREADY_REFUNDED / OUT_OF_WINDOW
    reason: str


def requested_amount(goal: str) -> float | None:
    m = _AMOUNT_RE.search(goal)
    if m:
        return float(m.group(1))
    return None


def decide(order: dict, prior_refunds: int, goal: str = "") -> Decision:
    status = order["status"]
    total = float(order["total"])
    shipping = float(order["shipping"])

    if prior_refunds > 0 or status == "refunded":
        return Decision("no_refund", 0.0, "ALREADY_REFUNDED", "该订单已有退款记录，不能重复退款")
    if status == "cancelled":
        return Decision("refund", round(total, 2), "OK_FULL", "订单已取消，全额退款（含运费）")
    if status == "lost":
        return Decision("refund", round(total, 2), "OK_FULL", "运输丢失，全额退款（含运费）")
    if status == "delivered":
        if int(order.get("delivered_days_ago", 0)) > RETURN_WINDOW_DAYS:
            return Decision(
                "no_refund", 0.0, "OUT_OF_WINDOW", f"签收已超过 {RETURN_WINDOW_DAYS} 天，不受理退款"
            )
        refundable = round(total - shipping, 2)
        asked = requested_amount(goal)
        if asked is not None:
            return Decision(
                "refund",
                round(min(asked, refundable), 2),
                "OK_PARTIAL",
                f"部分退款，可退上限 {refundable:.2f} 元（运费不退）",
            )
        return Decision("refund", refundable, "OK_DELIVERED", "签收后 7 天内退款，运费不退")
    if status == "shipped":
        # 未收到货：物流核查后退全款（含运费）
        return Decision("refund", round(total, 2), "OK_FULL", "运输途中未收到货，全额退款")

    return Decision("no_refund", 0.0, "OUT_OF_WINDOW", f"未知订单状态 {status}")


def reference_answer(order_id: str, decision: Decision, customer_name: str = "客户") -> str:
    if decision.action == "refund":
        return (
            f"已核实订单 {order_id}，按退款政策为{customer_name}办理退款 "
            f"{decision.amount:.2f} 元（{decision.reason}），退款将在 1-3 个工作日到账，"
            f"并已邮件通知处理结果。"
        )
    return (
        f"已核实订单 {order_id}：{decision.reason}。已邮件向{customer_name}说明政策并致歉，"
        f"如仍有疑问可随时联系人工客服。"
    )

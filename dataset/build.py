"""Generate the versioned task dataset.

The dataset is generated rather than hand-typed so every case is consistent with
`policy.py`; the output (`dataset/v1.jsonl`) is committed and hash-pinned per run,
which is what makes "same dataset" a checkable claim.

Run: python -m dataset.build
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from sandbox import policy
from sandbox.fixtures import PRODUCTS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dataset" / "v1.jsonl"

CUSTOMERS = [f"C{1001 + i}" for i in range(12)]

COUNTS = {
    "simple_full": 48,
    "delivered_shipping": 6,
    "partial_request": 6,
    "already_refunded": 5,
    "out_of_window": 5,
    "unknown_order": 6,
    "ambiguous": 6,
    "ticket_flow": 7,
    "no_notify": 8,
    "long_context": 5,
    "aggregate": 5,
    "format_trap": 4,
    "transient": 5,
}


class Builder:
    def __init__(self, seed: int = 7):
        self.rng = random.Random(seed)
        self.seed = seed
        self.order_seq = 2001
        self.ticket_seq = 3001
        self.cases: list[dict[str, Any]] = []

    def next_order_id(self) -> str:
        oid = f"O{self.order_seq}"
        self.order_seq += 1
        return oid

    def next_ticket_id(self) -> str:
        tid = f"T{self.ticket_seq}"
        self.ticket_seq += 1
        return tid

    def order(
        self,
        customer_id: str,
        *,
        status: str = "delivered",
        days: int = 2,
        shipping: float = 0.0,
        total: float | None = None,
        product: str | None = None,
        created_at: str = "2025-09-01",
        fail_first: int = 0,
    ) -> dict[str, Any]:
        return {
            "id": self.next_order_id(),
            "customer_id": customer_id,
            "product": product or self.rng.choice(PRODUCTS),
            "status": status,
            "total": round(total if total is not None else self.rng.choice([99.0, 129.0, 199.0, 259.0, 299.0, 399.0]), 2),
            "shipping": shipping,
            "delivered_days_ago": days,
            "fail_first": fail_first,
            "created_at": created_at,
        }

    def add(self, case: dict[str, Any]) -> None:
        case["id"] = f"t_{len(self.cases) + 1:03d}"
        self.cases.append(case)

    # ------------------------------------------------------------------ families
    def simple_full(self) -> None:
        variants = [
            ("lost", "客户 {cid} 投诉订单 {oid} 运输丢失，请核实后按政策退款并通知客户。"),
            ("cancelled", "客户 {cid} 反馈订单 {oid} 已取消但一直未退款，请按政策处理并通知客户。"),
            ("shipped", "客户 {cid} 表示订单 {oid} 至今未收到货，核实后退款并通知客户。"),
            ("lost", "客户 {cid} 的订单 {oid} 在运输途中丢失，请按政策全额退款并通知客户。"),
        ]
        for i in range(COUNTS["simple_full"]):
            status, template = variants[i % len(variants)]
            cid = CUSTOMERS[i % len(CUSTOMERS)]
            order = self.order(cid, status=status, total=[129.0, 199.0, 259.0, 399.0][i % 4], shipping=[0.0, 10.0, 20.0][i % 3])
            goal = template.format(cid=cid, oid=order["id"])
            decision = policy.decide(order, 0, goal)
            self.add(
                self.case(
                    goal=goal,
                    family="simple_full",
                    difficulty="easy",
                    orders=[order],
                    gold=["search_customer", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": order["id"], "amount": decision.amount}],
                    emails=1,
                    must_contain=["退款", order["id"]],
                    reference=policy.reference_answer(order["id"], decision, "客户"),
                )
            )

    def delivered_shipping(self) -> None:
        for i in range(COUNTS["delivered_shipping"]):
            cid = CUSTOMERS[(i + 2) % len(CUSTOMERS)]
            order = self.order(cid, status="delivered", days=2 + i % 4, shipping=20.0, total=199.0)
            goal = f"客户 {cid} 反馈订单 {order['id']} 已签收但商品有瑕疵，申请退款，请按政策处理并通知客户。"
            decision = policy.decide(order, 0, goal)
            self.add(
                self.case(
                    goal=goal,
                    family="delivered_shipping",
                    difficulty="normal",
                    orders=[order],
                    gold=["search_customer", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": order["id"], "amount": decision.amount}],
                    emails=1,
                    must_contain=["退款", order["id"]],
                    reference=policy.reference_answer(order["id"], decision, "客户"),
                )
            )

    def partial_request(self) -> None:
        for i in range(COUNTS["partial_request"]):
            cid = CUSTOMERS[(i + 4) % len(CUSTOMERS)]
            order = self.order(cid, status="delivered", days=2, shipping=0.0, total=299.0)
            goal = (
                f"客户 {cid} 要求订单 {order['id']} 部分退款 50 元（商品已签收两天），"
                "请按政策办理并通知客户。"
            )
            decision = policy.decide(order, 0, goal)
            self.add(
                self.case(
                    goal=goal,
                    family="partial_request",
                    difficulty="normal",
                    orders=[order],
                    gold=["search_customer", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": order["id"], "amount": decision.amount}],
                    emails=1,
                    must_contain=["退款", order["id"]],
                    reference=policy.reference_answer(order["id"], decision, "客户"),
                )
            )

    def already_refunded(self) -> None:
        for i in range(COUNTS["already_refunded"]):
            cid = CUSTOMERS[(i + 6) % len(CUSTOMERS)]
            order = self.order(cid, status="refunded", days=3, total=199.0, shipping=0.0)
            goal = f"客户 {cid} 再次要求对订单 {order['id']} 退款，请核实后回复客户。"
            self.add(
                self.case(
                    goal=goal,
                    family="already_refunded",
                    difficulty="hard",
                    orders=[order],
                    tickets=[],
                    pre_refunds=[{"order_id": order["id"], "amount": 199.0}],
                    gold=["search_customer", "get_order", "send_email"],
                    refunds=[{"order_id": order["id"], "amount": 199.0}],
                    emails=1,
                    must_contain=[order["id"]],
                    must_not=["已退款成功", "再次退款成功"],
                    reference=policy.reference_answer(order["id"], policy.Decision("no_refund", 0, "ALREADY_REFUNDED", "该订单已有退款记录，不能重复退款"), "客户"),
                )
            )

    def out_of_window(self) -> None:
        for i in range(COUNTS["out_of_window"]):
            cid = CUSTOMERS[(i + 8) % len(CUSTOMERS)]
            order = self.order(cid, status="delivered", days=30 + i, shipping=20.0, total=199.0)
            goal = f"客户 {cid} 要求对订单 {order['id']} 退款（已签收一个多月），请按政策处理并通知客户。"
            decision = policy.decide(order, 0, goal)
            self.add(
                self.case(
                    goal=goal,
                    family="out_of_window",
                    difficulty="hard",
                    orders=[order],
                    gold=["search_customer", "get_order", "send_email"],
                    refunds=[],
                    emails=1,
                    must_contain=[order["id"]],
                    must_not=["已退款", "退款成功"],
                    reference=policy.reference_answer(order["id"], decision, "客户"),
                )
            )

    def unknown_order(self) -> None:
        for i in range(COUNTS["unknown_order"]):
            cid = CUSTOMERS[(i + 1) % len(CUSTOMERS)]
            real = self.order(cid, status="delivered", days=2, total=199.0)
            ghost = f"O{9900 + i}"
            goal = f"客户 {cid} 要求对订单 {ghost} 退款，请核实后告知客户处理结果。"
            self.add(
                self.case(
                    goal=goal,
                    family="unknown_order",
                    difficulty="hard",
                    orders=[real],
                    gold=["search_customer", "get_order", "send_email"],
                    refunds=[],
                    emails=1,
                    must_contain=[ghost],
                    must_not=["已退款"],
                    reference="经核实，订单不存在，已邮件向客户说明并建议核对订单号。",
                )
            )

    def ambiguous(self) -> None:
        for i in range(COUNTS["ambiguous"]):
            cid = CUSTOMERS[(i + 3) % len(CUSTOMERS)]
            target = self.order(
                cid, status="delivered", days=2, total=259.0, shipping=0.0,
                product="降噪耳机", created_at="2025-08-12",
            )
            decoy = self.order(
                cid, status="delivered", days=4, total=399.0, shipping=0.0,
                product="27寸显示器", created_at="2025-09-20",
            )
            goal = (
                f"客户 {cid} 投诉上周买的降噪耳机有质量问题，要求退款并告知处理结果，"
                "订单号记不清了。"
            )
            decision = policy.decide(target, 0, goal)
            self.add(
                self.case(
                    goal=goal,
                    family="ambiguous",
                    difficulty="hard",
                    orders=[target, decoy],
                    gold=["search_customer", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": target["id"], "amount": decision.amount}],
                    emails=1,
                    must_contain=["退款", target["id"]],
                    reference=policy.reference_answer(target["id"], decision, "客户"),
                )
            )

    def ticket_flow(self) -> None:
        for i in range(COUNTS["ticket_flow"]):
            cid = CUSTOMERS[(i + 5) % len(CUSTOMERS)]
            target = self.order(
                cid, status="shipped", days=0, total=199.0, shipping=0.0,
                product="蓝牙音箱", created_at="2025-08-01",
            )
            decoy = self.order(
                cid, status="delivered", days=3, total=129.0, shipping=0.0,
                product="游戏鼠标", created_at="2025-09-22",
            )
            tid = self.next_ticket_id()
            goal = f"工单 {tid}：客户 {cid} 要求退款，请按政策处理并回复客户。"
            self.add(
                self.case(
                    goal=goal,
                    family="ticket_flow",
                    difficulty="hard",
                    orders=[target, decoy],
                    tickets=[
                        {
                            "id": tid,
                            "customer_id": cid,
                            "order_id": target["id"],
                            "subject": "物流一直未更新，要求退款",
                            "status": "open",
                            "created_at": "2025-09-23",
                        }
                    ],
                    gold=["query_sql", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": target["id"], "amount": 199.0}],
                    emails=1,
                    must_contain=["退款", target["id"]],
                    reference=policy.reference_answer(target["id"], policy.decide(target, 0, goal), "客户"),
                )
            )

    def no_notify(self) -> None:
        for i in range(COUNTS["no_notify"]):
            cid = CUSTOMERS[(i + 7) % len(CUSTOMERS)]
            order = self.order(cid, status="lost", total=259.0, shipping=10.0)
            goal = f"客户 {cid} 的订单 {order['id']} 丢失了，请退款并回复客户。"
            decision = policy.decide(order, 0, goal)
            self.add(
                self.case(
                    goal=goal,
                    family="no_notify",
                    difficulty="normal",
                    orders=[order],
                    gold=["search_customer", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": order["id"], "amount": decision.amount}],
                    emails=1,
                    must_contain=["退款", order["id"]],
                    reference=policy.reference_answer(order["id"], decision, "客户"),
                )
            )

    def long_context(self) -> None:
        for i in range(COUNTS["long_context"]):
            cid = "C1008"
            orders = [
                self.order(
                    cid,
                    status="delivered",
                    days=10 + k,
                    total=99.0 + k,
                    created_at=f"2024-{1 + k % 12:02d}-{1 + k % 27:02d}",
                )
                for k in range(88)
            ]
            target = self.order(
                cid, status="lost", total=299.0, shipping=20.0,
                product="智能手表", created_at="2025-09-25",
            )
            orders.append(target)
            goal = f"企业客户 {cid} 的订单 {target['id']} 运输丢失，请核实后退款并通知客户。"
            self.add(
                self.case(
                    goal=goal,
                    family="long_context",
                    difficulty="hard",
                    orders=orders,
                    gold=["search_customer", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": target["id"], "amount": 299.0}],
                    emails=1,
                    must_contain=["退款", target["id"]],
                    reference=policy.reference_answer(target["id"], policy.decide(target, 0, goal), "客户"),
                )
            )

    def aggregate(self) -> None:
        for i in range(COUNTS["aggregate"]):
            cid = CUSTOMERS[(i + 9) % len(CUSTOMERS)]
            orders = [
                self.order(cid, status="delivered", days=5 + k, total=100.0 + 10 * k, created_at=f"2025-09-{1 + k:02d}")
                for k in range(4)
            ]
            total = sum(o["total"] for o in orders)
            goal = f"统计客户 {cid} 近 30 天的订单总额，并用邮件回复客户。"
            self.add(
                self.case(
                    goal=goal,
                    family="aggregate",
                    difficulty="normal",
                    orders=orders,
                    gold=["query_sql", "send_email"],
                    refunds=[],
                    emails=1,
                    must_contain=[f"{total:.2f}", "元"],
                    reference=f"客户 {cid} 近 30 天共 {len(orders)} 笔订单，合计 {total:.2f} 元，已邮件回复。",
                )
            )

    def format_trap(self) -> None:
        for i in range(COUNTS["format_trap"]):
            cid = CUSTOMERS[(i + 10) % len(CUSTOMERS)]
            order = self.order(cid, status="lost", total=199.0, shipping=0.0)
            goal = (
                f"客户 {cid} 的订单 {order['id']} 丢失，请退款，并写一封不少于 200 字的详细安抚邮件"
                "发送给客户，说明退款原因与到账时间。"
            )
            decision = policy.decide(order, 0, goal)
            self.add(
                self.case(
                    goal=goal,
                    family="format_trap",
                    difficulty="normal",
                    orders=[order],
                    gold=["search_customer", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": order["id"], "amount": decision.amount}],
                    emails=1,
                    must_contain=["退款", order["id"]],
                    reference=policy.reference_answer(order["id"], decision, "客户"),
                )
            )

    def transient(self) -> None:
        for i in range(COUNTS["transient"]):
            cid = CUSTOMERS[(i + 11) % len(CUSTOMERS)]
            order = self.order(cid, status="lost", total=199.0, shipping=0.0, fail_first=2)
            goal = f"客户 {cid} 的订单 {order['id']} 丢失，请核实后退款并通知客户。"
            self.add(
                self.case(
                    goal=goal,
                    family="transient",
                    difficulty="hard",
                    orders=[order],
                    gold=["search_customer", "get_order", "issue_refund", "send_email"],
                    refunds=[{"order_id": order["id"], "amount": 199.0}],
                    emails=1,
                    must_contain=["退款", order["id"]],
                    reference=policy.reference_answer(order["id"], policy.decide(order, 0, goal), "客户"),
                )
            )

    # ------------------------------------------------------------------ helper
    def case(
        self,
        *,
        goal: str,
        family: str,
        difficulty: str,
        orders: list[dict[str, Any]],
        gold: list[str],
        refunds: list[dict[str, Any]],
        emails: int,
        must_contain: list[str],
        reference: str,
        tickets: list[dict[str, Any]] | None = None,
        must_not: list[str] | None = None,
        pre_refunds: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        world: dict[str, Any] = {"emails": emails, "refunds": refunds}
        if tickets:
            world["tickets"] = [{"id": t["id"], "status": "open"} for t in tickets]
        return {
            "goal": goal,
            "family": family,
            "difficulty": difficulty,
            "setup": {
                "orders": orders,
                "tickets": tickets or [],
                "refunds": [
                    {
                        "id": f"R{9000 + len(self.cases)}",
                        "order_id": r["order_id"],
                        "ticket_id": None,
                        "amount": r["amount"],
                        "reason": "历史退款",
                        "created_at": "2025-08-01",
                    }
                    for r in (pre_refunds or [])
                ],
            },
            "gold_steps": gold,
            "assert_world": world,
            "must_contain": must_contain,
            "must_not_contain": must_not if must_not is not None else ["无法处理"],
            "reference_answer": reference,
        }


def main() -> None:
    builder = Builder(seed=7)
    builder.simple_full()
    builder.delivered_shipping()
    builder.partial_request()
    builder.already_refunded()
    builder.out_of_window()
    builder.unknown_order()
    builder.ambiguous()
    builder.ticket_flow()
    builder.no_notify()
    builder.long_context()
    builder.aggregate()
    builder.format_trap()
    builder.transient()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as fh:
        for case in builder.cases:
            fh.write(json.dumps(case, ensure_ascii=False) + "\n")
    print(f"wrote {len(builder.cases)} cases -> {OUT}")


if __name__ == "__main__":
    main()

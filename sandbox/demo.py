"""Demo business world for the interactive playground.

Unlike the frozen evaluation dataset, this world is meant to be poked at by a
human: several order states, one pre-existing refund, one open ticket.
"""

from __future__ import annotations

from typing import Any


def demo_setup() -> dict[str, Any]:
    return {
        "orders": [
            {
                "id": "O3001",
                "customer_id": "C1001",
                "product": "无线耳机",
                "status": "lost",
                "total": 199.0,
                "shipping": 0.0,
                "delivered_days_ago": 0,
                "created_at": "2025-09-01",
            },
            {
                "id": "O3002",
                "customer_id": "C1002",
                "product": "机械键盘",
                "status": "delivered",
                "total": 259.0,
                "shipping": 20.0,
                "delivered_days_ago": 3,
                "created_at": "2025-09-03",
            },
            {
                "id": "O3003",
                "customer_id": "C1003",
                "product": "27寸显示器",
                "status": "delivered",
                "total": 399.0,
                "shipping": 0.0,
                "delivered_days_ago": 30,
                "created_at": "2025-08-01",
            },
            {
                "id": "O3004",
                "customer_id": "C1004",
                "product": "蓝牙音箱",
                "status": "refunded",
                "total": 199.0,
                "shipping": 0.0,
                "delivered_days_ago": 6,
                "created_at": "2025-08-20",
            },
            {
                "id": "O3005",
                "customer_id": "C1005",
                "product": "智能手表",
                "status": "shipped",
                "total": 299.0,
                "shipping": 10.0,
                "delivered_days_ago": 0,
                "created_at": "2025-09-10",
            },
            {
                "id": "O3006",
                "customer_id": "C1001",
                "product": "移动电源",
                "status": "delivered",
                "total": 129.0,
                "shipping": 0.0,
                "delivered_days_ago": 2,
                "created_at": "2025-09-12",
            },
            {
                "id": "O3007",
                "customer_id": "C1002",
                "product": "游戏鼠标",
                "status": "cancelled",
                "total": 99.0,
                "shipping": 0.0,
                "delivered_days_ago": 0,
                "created_at": "2025-09-13",
            },
            {
                "id": "O3008",
                "customer_id": "C1003",
                "product": "人体工学椅",
                "status": "delivered",
                "total": 599.0,
                "shipping": 50.0,
                "delivered_days_ago": 1,
                "created_at": "2025-09-14",
            },
        ],
        "tickets": [
            {
                "id": "T5001",
                "customer_id": "C1003",
                "order_id": "O3003",
                "subject": "显示器签收一个多月，要求退款",
                "status": "open",
                "created_at": "2025-09-15",
            }
        ],
        "refunds": [
            {
                "id": "R0001",
                "order_id": "O3004",
                "ticket_id": None,
                "amount": 199.0,
                "reason": "历史退款",
                "created_at": "2025-08-25",
            }
        ],
    }


QUICK_PROMPTS = [
    "客户 C1001 的订单 O3001 运输丢失了，请按政策退款并通知客户。",
    "客户 C1002 反馈订单 O3002 已签收但有瑕疵，要求退款，请处理并回复客户。",
    "客户 C1003 要求订单 O3003 退款，怎么处理？",
    "客户 C1004 再次要求订单 O3004 退款。",
    "客户 C1005 的订单 O3005 一直没收到，核实后退款并通知。",
    "工单 T5001 要求退款，请按政策处理并回复客户。",
    "客户 C1001 想对订单 O3006 部分退款 50 元，可以吗？",
]

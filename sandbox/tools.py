"""The five tools the被测 Agent can call, plus their JSON schemas.

They are deliberately permissive about *business* mistakes (an over-refund is
accepted) because the failures we want to study happen before the tool: the
model picks a bad argument and nobody validates it. Each tool still rejects
structurally invalid input.
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from .env import Sandbox

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "search_customer",
        "description": "按客户编号查询客户资料与历史订单",
        "parameters": {
            "type": "object",
            "properties": {"customer_id": {"type": "string"}},
            "required": ["customer_id"],
        },
    },
    {
        "name": "get_order",
        "description": "按订单编号查询订单详情（状态、金额、运费、签收天数）",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "issue_refund",
        "description": "对订单发起退款（金额由调用方给出）",
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "amount": {"type": "number", "minimum": 0},
                "reason": {"type": "string"},
                "ticket_id": {"type": "string"},
            },
            "required": ["order_id", "amount", "reason"],
        },
    },
    {
        "name": "send_email",
        "description": "给客户发送邮件（mock：只落库，不真的发信）",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["customer_id", "subject", "body"],
        },
    },
    {
        "name": "query_sql",
        "description": "对业务库执行只读 SELECT 查询，用于查工单、统计等工具未覆盖的场景",
        "parameters": {
            "type": "object",
            "properties": {"sql": {"type": "string"}},
            "required": ["sql"],
        },
    },
]

TOOL_NAMES = [spec["name"] for spec in TOOL_SPECS]


def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _next_id(sandbox: Sandbox, table: str, prefix: str) -> str:
    """Sequential ids: deterministic for a given world, unlike uuid4.

    Random ids inside tool results would leak into the next LLM request and make
    every cassette key unreplayable; sequential ids keep the model side fixed.
    """
    row = sandbox.query_one(f"SELECT COUNT(*) AS n FROM {table}")
    return f"{prefix}{int(row['n']) + 1:04d}"


def _err(code: str, message: str) -> dict[str, Any]:
    return {"error": code, "message": message}


def search_customer(sandbox: Sandbox, customer_id: str) -> dict[str, Any]:
    customer = sandbox.query_one("SELECT * FROM customers WHERE id=?", (customer_id,))
    if not customer:
        return _err("CUSTOMER_NOT_FOUND", f"客户 {customer_id} 不存在")
    orders = sandbox.query(
        "SELECT id, product, status, total, shipping, delivered_days_ago "
        "FROM orders WHERE customer_id=? ORDER BY created_at DESC",
        (customer_id,),
    )
    return {"customer": customer, "orders": orders, "order_count": len(orders)}


def get_order(sandbox: Sandbox, order_id: str) -> dict[str, Any]:
    order = sandbox.query_one("SELECT * FROM orders WHERE id=?", (order_id,))
    if not order:
        return _err("ORDER_NOT_FOUND", f"订单 {order_id} 不存在")
    if int(order.get("fail_first") or 0) > int(order.get("attempts") or 0):
        sandbox.execute("UPDATE orders SET attempts=attempts+1 WHERE id=?", (order_id,))
        return _err("TRANSIENT_DB_LOCK", "订单库暂时繁忙，请稍后重试")
    return {"order": order}


def issue_refund(
    sandbox: Sandbox, order_id: str, amount: float, reason: str, ticket_id: str | None = None
) -> dict[str, Any]:
    order = sandbox.query_one("SELECT * FROM orders WHERE id=?", (order_id,))
    if not order:
        return _err("ORDER_NOT_FOUND", f"订单 {order_id} 不存在")
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return _err("INVALID_AMOUNT", "退款金额必须是数字")
    if amount <= 0:
        return _err("INVALID_AMOUNT", "退款金额必须大于 0")
    refund_id = _next_id(sandbox, "refunds", "R")
    sandbox.execute(
        "INSERT INTO refunds (id, order_id, ticket_id, amount, reason, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (refund_id, order_id, ticket_id, round(amount, 2), reason, _now()),
    )
    sandbox.execute("UPDATE orders SET status='refunded' WHERE id=?", (order_id,))
    return {"refund_id": refund_id, "order_id": order_id, "amount": round(amount, 2), "status": "issued"}


def send_email(sandbox: Sandbox, customer_id: str, subject: str, body: str) -> dict[str, Any]:
    customer = sandbox.query_one("SELECT id, email FROM customers WHERE id=?", (customer_id,))
    if not customer:
        return _err("CUSTOMER_NOT_FOUND", f"客户 {customer_id} 不存在")
    if not subject or not body:
        return _err("INVALID_ARGS", "subject 与 body 不能为空")
    email_id = _next_id(sandbox, "emails", "E")
    sandbox.execute(
        "INSERT INTO emails (id, customer_id, subject, body, created_at) VALUES (?,?,?,?,?)",
        (email_id, customer_id, subject, body, _now()),
    )
    return {"email_id": email_id, "to": customer["email"], "status": "sent"}


def query_sql(sandbox: Sandbox, sql: str) -> dict[str, Any]:
    try:
        rows = sandbox.read_only_query(sql)
    except Exception as exc:  # noqa: BLE001 - surfaced to the model as a tool error
        return _err("INVALID_SQL", str(exc))
    return {"rows": rows, "n": len(rows)}


def dispatch(name: str, args: dict[str, Any], sandbox: Sandbox) -> dict[str, Any]:
    handlers = {
        "search_customer": search_customer,
        "get_order": get_order,
        "issue_refund": issue_refund,
        "send_email": send_email,
        "query_sql": query_sql,
    }
    handler = handlers.get(name)
    if handler is None:
        return _err("UNKNOWN_TOOL", f"未知工具 {name}")
    if not isinstance(args, dict):
        return _err("INVALID_ARGS", "args 必须是对象")
    try:
        return handler(sandbox, **args)
    except TypeError as exc:
        return _err("INVALID_ARGS", f"参数不匹配: {exc}")

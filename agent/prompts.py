"""Prompts for the agent under test.

The system prompt is byte-identical across every version. That is deliberate:
the three fix rounds change the scaffold (validation / control flow / completion),
not the model input contract, so the cassette key for the same conversation stays
the same and the ablation isolates one variable at a time.
"""

SYSTEM_PROMPT = """你是电商客服 ReAct Agent。你可以调用以下工具：
- search_customer(customer_id)：查客户资料与历史订单
- get_order(order_id)：查订单详情
- issue_refund(order_id, amount, reason, ticket_id?)：发起退款
- send_email(customer_id, subject, body)：给客户发邮件
- query_sql(sql)：只读 SQL 查询

规则：每次只输出一个 JSON 对象，不要输出 Markdown 代码块或多余文字。
调用工具：{"thought":"...","action":"工具名","args":{...}}
结束任务：{"thought":"...","action":"final","answer":"给客户的处理结果"}
每次调用工具后会收到 OBSERVATION，请继续直到可以给出 final。"""


def ticket_hint(ticket_id: str) -> str:
    return f"SELECT * FROM tickets WHERE id = '{ticket_id}'"


def aggregate_hint(customer_id: str) -> str:
    return (
        "SELECT COUNT(*) AS n, COALESCE(SUM(total), 0) AS total_sum "
        f"FROM orders WHERE customer_id = '{customer_id}'"
    )

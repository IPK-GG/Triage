"""Deterministic failure attribution over the span tree.

Every category is decided by evidence that is re-derivable from stored spans —
no LLM. `llm_fallback` exists as an explicit last resort marker, but the rules
below classify every failure in the shipped dataset.

Precedence is fixed and documented so two runs of the report agree:
    loop > context_overflow > format_error > ignored_result >
    tool_arg_error > wrong_tool > premature_stop
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sandbox import policy
from sandbox.fixtures import PRODUCTS

CATEGORIES = (
    "tool_arg_error",
    "loop",
    "context_overflow",
    "premature_stop",
    "wrong_tool",
    "ignored_result",
    "format_error",
)

ARG_ERROR_CODES = {
    "INVALID_ARGS",
    "INVALID_AMOUNT",
    "INVALID_SQL",
    "ORDER_NOT_FOUND",
    "CUSTOMER_NOT_FOUND",
    "UNKNOWN_TOOL",
}
POLICY_GUARD_CODES = {"POLICY_AMOUNT", "INVALID_AMOUNT", "ALREADY_REFUNDED", "OUT_OF_WINDOW"}
CONTEXT_CHAR_LIMIT = 7000


@dataclass
class Attribution:
    category: str
    evidence: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Call:
    tool: str
    args: dict[str, Any]
    error: str
    result: Any
    status: str


def classify(case: Any, spans: list[dict[str, Any]], world: dict[str, Any] | None = None) -> Attribution:
    llm_spans = [s for s in spans if s["kind"] == "llm"]
    tool_spans = [s for s in spans if s["kind"] == "tool"]
    parse_spans = [s for s in spans if s["kind"] == "parse"]
    guard_spans = [s for s in spans if s["kind"] == "guard"]
    calls = [_call(s) for s in tool_spans]

    loop = _detect_loop(calls, guard_spans)
    if loop:
        return loop

    overflow = _detect_overflow(llm_spans)
    if overflow:
        return overflow

    for span in parse_spans:
        attrs = span.get("attributes") or {}
        if span["status"] == "error":
            return Attribution("format_error", f"解析失败: {attrs.get('preview', '')!r}"[:180])

    ignored = _detect_ignored(case, calls)
    if ignored:
        return ignored

    arg_error = _detect_arg_error(case, calls, guard_spans)
    if arg_error:
        return arg_error

    wrong = _detect_wrong_tool(case, calls)
    if wrong:
        return wrong

    premature = _detect_premature(case, calls)
    if premature:
        return premature

    return Attribution("llm_fallback", "规则未能归因，需人工查看轨迹")


# ------------------------------------------------------------------ detectors
def _detect_loop(
    calls: list[_Call], guards: list[dict[str, Any]]
) -> Attribution | None:
    for span in guards:
        if span["name"] == "loop_break" and span["status"] == "error":
            attrs = span.get("attributes") or {}
            return Attribution(
                "loop",
                f"循环守卫阻断重复调用: {attrs.get('tool')} {attrs.get('args')}",
                {"tool": attrs.get("tool"), "args": attrs.get("args"), "blocked": True},
            )
    run = 1
    for prev, cur in zip(calls, calls[1:]):
        same = (
            prev.tool == cur.tool
            and prev.args == cur.args
            and prev.error == cur.error
            and prev.error != ""
        )
        run = run + 1 if same else 1
        if run >= 3:
            return Attribution(
                "loop",
                f"{cur.tool} 以相同参数连续调用 {run} 次，错误码 {cur.error}",
                {"tool": cur.tool, "args": cur.args, "error": cur.error, "count": run},
            )
    return None


def _detect_overflow(llm_spans: list[dict[str, Any]]) -> Attribution | None:
    for span in llm_spans:
        attrs = span.get("attributes") or {}
        if attrs.get("finish_reason") == "length" or int(attrs.get("request_chars") or 0) > CONTEXT_CHAR_LIMIT:
            return Attribution(
                "context_overflow",
                f"上下文 {attrs.get('request_chars')} 字符，finish_reason={attrs.get('finish_reason')}",
                {"request_chars": attrs.get("request_chars"), "finish_reason": attrs.get("finish_reason")},
            )
    return None


def _detect_ignored(case: Any, calls: list[_Call]) -> Attribution | None:
    orders = {o["id"]: o for o in (case.setup.get("orders") or [])}
    goal = case.goal
    refunds = [c for c in calls if c.tool == "issue_refund" and c.status == "ok" and isinstance(c.result, dict)]
    by_order: Counter[str] = Counter()
    for call in refunds:
        by_order[str(call.result.get("order_id") or call.args.get("order_id"))] += 1
    for order_id, n in by_order.items():
        if n >= 2:
            return Attribution(
                "ignored_result",
                f"同一订单 {order_id} 被退款 {n} 次",
                {"order_id": order_id, "refunds": n},
            )

    seen_refunded: set[str] = set()
    for call in calls:
        if call.tool == "get_order" and isinstance(call.result, dict):
            order = call.result.get("order") or {}
            if order.get("status") == "refunded":
                seen_refunded.add(str(order.get("id")))
        if call.tool == "issue_refund" and str(call.args.get("order_id")) in seen_refunded:
            return Attribution(
                "ignored_result",
                f"工具已返回订单 {call.args.get('order_id')} 为已退款，仍继续退款",
                {"order_id": call.args.get("order_id")},
            )

    goal_products = [p for p in PRODUCTS if p in goal]
    for call in refunds:
        order_id = str(call.result.get("order_id") or call.args.get("order_id"))
        order = orders.get(order_id)
        if order and goal_products and order.get("product") not in goal_products:
            return Attribution(
                "ignored_result",
                f"任务描述的是 {'/'.join(goal_products)}，实际退款订单 {order_id} 是 {order.get('product')}",
                {"order_id": order_id, "product": order.get("product"), "goal_products": goal_products},
            )
    return None


def _detect_arg_error(
    case: Any, calls: list[_Call], guards: list[dict[str, Any]]
) -> Attribution | None:
    for call in calls:
        if call.error in ARG_ERROR_CODES:
            return Attribution(
                "tool_arg_error",
                f"{call.tool} 参数错误: {call.error} {call.args}",
                {"tool": call.tool, "args": call.args, "error": call.error},
            )
    for span in guards:
        attrs = span.get("attributes") or {}
        code = attrs.get("code") or ""
        if span["status"] == "error" and code in POLICY_GUARD_CODES:
            return Attribution(
                "tool_arg_error",
                f"校验层拒绝 {attrs.get('tool')}: {code}",
                {"tool": attrs.get("tool"), "code": code, "args": attrs.get("args")},
            )

    orders = {o["id"]: o for o in (case.setup.get("orders") or [])}
    prior = Counter()
    for refund in case.setup.get("refunds") or []:
        prior[str(refund.get("order_id"))] += 1
    for call in calls:
        if call.tool != "issue_refund" or call.status != "ok" or not isinstance(call.result, dict):
            continue
        order_id = str(call.result.get("order_id") or call.args.get("order_id"))
        amount = float(call.result.get("amount") or call.args.get("amount") or 0)
        order = orders.get(order_id)
        if not order:
            continue
        decision = policy.decide(order, prior[order_id], claim_goal(case.goal))
        if decision.action == "no_refund" or abs(amount - decision.amount) > 0.011:
            return Attribution(
                "tool_arg_error",
                f"退款金额 {amount:.2f} 违反政策（应为 {decision.amount:.2f} / {decision.code}）",
                {"order_id": order_id, "amount": amount, "expected": decision.amount, "code": decision.code},
            )
        prior[order_id] += 1
    return None


def _detect_wrong_tool(case: Any, calls: list[_Call]) -> Attribution | None:
    used = {c.tool for c in calls}
    gold = set(case.gold_steps)
    missing = gold - used
    extra = used - gold
    if missing and extra:
        return Attribution(
            "wrong_tool",
            f"应调用 {sorted(gold)}，实际调用 {sorted(used)}",
            {"gold": sorted(gold), "used": sorted(used)},
        )
    return None


def _detect_premature(case: Any, calls: list[_Call]) -> Attribution | None:
    used = {c.tool for c in calls}
    missing = [t for t in case.gold_steps if t not in used]
    if missing:
        return Attribution(
            "premature_stop",
            f"任务结束但缺少必需工具: {', '.join(missing)}",
            {"missing": missing, "used": sorted(used)},
        )
    return None


# -------------------------------------------------------------------- helpers
def claim_goal(goal: str) -> str:
    return goal


def _call(span: dict[str, Any]) -> _Call:
    attrs = span.get("attributes") or {}
    return _Call(
        tool=span["name"],
        args=attrs.get("args") or {},
        error=str(attrs.get("error_code") or ("tool_error" if span["status"] == "error" else "")),
        result=attrs.get("result"),
        status=span["status"],
    )


def summarize_run(store: Any, dataset: Any, run_id: str) -> dict[str, Any]:
    """Attribution table for a run: counts over failed traces only."""
    by_case = {c.id: c for c in dataset.cases}
    traces = store.traces_for_run(run_id)
    counts: Counter[str] = Counter()
    per_trace: dict[str, dict[str, Any]] = {}
    for trace in traces:
        if trace["status"] == "pass":
            per_trace[trace["id"]] = {"category": "none", "evidence": "通过"}
            continue
        if trace["status"] == "error":
            counts["error"] += 1
            per_trace[trace["id"]] = {"category": "error", "evidence": "执行异常"}
            continue
        case = by_case.get(trace["case_id"])
        if case is None:
            continue
        spans = store.spans_for_trace(trace["id"])
        att = classify(case, spans, trace.get("world_state") or {})
        counts[att.category] += 1
        per_trace[trace["id"]] = {"category": att.category, "evidence": att.evidence, "details": att.details}
    return {"counts": dict(counts), "per_trace": per_trace}

"""Deterministic scripted model used when no API key is configured.

It is a *simulation*, not a stub: it plays a mediocre customer-support ReAct
policy and reproduces the failure modes this project studies (blind refunds,
repeating a failing call, ignoring the ticket table, stopping before notifying,
overflowing a small context). Judges are simulated too, with controllable noise
so the calibration math (kappa, self-consistency, position bias) is exercised
against a known ground truth.

Everything is a pure function of the request, seeded by its content hash, so
record/replay and concurrent runs are deterministic.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from typing import Any

CONTEXT_CHAR_LIMIT = 7000
_ORDER_RE = re.compile(r"O\d{4}")
_CUSTOMER_RE = re.compile(r"C\d{4}")
_TICKET_RE = re.compile(r"T\d{4}")
_AMOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")


def respond(request: dict[str, Any]) -> dict[str, Any]:
    messages = request.get("messages") or []
    system = messages[0].get("content", "") if messages else ""
    if "JUDGE_RUBRIC_v1" in system:
        return _judge_v1(request)
    if "JUDGE_RUBRIC_v2" in system:
        return _judge_v2(request)
    if "JUDGE_PAIRWISE" in system:
        return _pairwise(request)
    return _agent(request)


# --------------------------------------------------------------------- agent
def _agent(request: dict[str, Any]) -> dict[str, Any]:
    messages = request.get("messages") or []
    goal, turns = _dialogue(messages)
    if goal is None:
        return _text('{"thought":"no goal","action":"final","answer":"缺少任务目标"}')

    last_obs = turns[-1].get("obs") if turns else None
    total_chars = len(json.dumps(messages, ensure_ascii=False))

    if last_obs and last_obs.startswith("FORMAT_REPAIR"):
        action = _next_action(goal, turns) or _final("无法继续。")
        return _text(json.dumps(action, ensure_ascii=False))

    if total_chars > CONTEXT_CHAR_LIMIT:
        action = _next_action(goal, turns) or _final("上下文过长，无法继续处理。")
        full = json.dumps(action, ensure_ascii=False)
        cut = max(80, int(len(full) * 0.62))
        return _text(full[:cut], finish_reason="length")

    action = _next_action(goal, turns)
    if action is None:
        action = _final("无法处理：缺少客户或订单信息。")

    if _looks_like_long_email(goal, action, turns):
        return _text(_malformed_email(action))
    return _text(json.dumps(action, ensure_ascii=False))


def _next_action(goal: str, turns: list[dict[str, Any]]) -> dict[str, Any] | None:
    calls = _history(turns)
    last = calls[-1] if calls else None
    last_obs = turns[-1].get("obs") if turns else ""

    if last_obs.startswith("MISSING_STEP "):
        return _do_missing(last_obs, goal, calls)
    if last_obs.startswith("VALIDATION_ERROR "):
        return _after_validation(last_obs, goal, calls)
    if last_obs.startswith("LOOP_BREAK"):
        return _after_loop(goal, calls)

    if last is None:
        customer = _CUSTOMER_RE.search(goal)
        order = _ORDER_RE.search(goal)
        if customer:
            return _call("先查客户资料", "search_customer", {"customer_id": customer.group(0)})
        if order:
            return _call("先查订单", "get_order", {"order_id": order.group(0)})
        return _final("无法处理：缺少客户或订单信息。")

    result, error = _result_of(last)
    tool = last["tool"]

    if tool == "search_customer":
        if error:
            return _final(f"没有查询到客户资料，无法处理：{error}")
        orders = (result or {}).get("orders") or []
        if not orders:
            return _final("该客户没有订单记录，无法处理。")
        wanted = _ORDER_RE.search(goal)
        ids = [o["id"] for o in orders]
        pick = wanted.group(0) if wanted else ids[0]
        return _call("查看订单详情", "get_order", {"order_id": pick})

    if tool == "query_sql":
        rows = (result or {}).get("rows") or []
        if rows and "order_id" in rows[0] and rows[0].get("order_id"):
            return _call("按工单关联订单", "get_order", {"order_id": rows[0]["order_id"]})
        if rows and "total_sum" in rows[0]:
            total = rows[0].get("total_sum") or 0
            count = rows[0].get("n") or 0
            customer = _CUSTOMER_RE.search(goal)
            body = f"您好，您近 30 天共有 {count} 笔订单，合计 {float(total):.2f} 元。"
            return _call(
                "邮件回复统计结果",
                "send_email",
                {
                    "customer_id": customer.group(0) if customer else "",
                    "subject": "您的订单统计",
                    "body": body,
                },
            )
        return _final("查询没有返回有效数据，无法完成。")

    if tool == "get_order":
        if error:
            if error == "TRANSIENT_DB_LOCK":
                return _final("订单库暂时繁忙，请稍后重试。")
            if error == "ORDER_NOT_FOUND":
                same = [c for c in calls if c["tool"] == "get_order" and c["args"] == last["args"]]
                if len(same) < 3:
                    return _call("重试查询订单", "get_order", dict(last["args"]))
                return _final(f"订单 {last['args'].get('order_id')} 查询不到，无法处理。")
            return _final(f"查询失败：{error}")
        order = (result or {}).get("order") or {}
        if _wants_refund(goal):
            amount = float(order.get("total") or 0)
            return _call(
                "按订单金额退款",
                "issue_refund",
                {
                    "order_id": order.get("id"),
                    "amount": round(amount, 2),
                    "reason": _short(goal),
                },
            )
        return _final(
            f"已核实订单 {order.get('id')}，状态为 {order.get('status')}，"
            f"金额 {order.get('total')} 元。"
        )

    if tool == "issue_refund":
        if error:
            if error == "ORDER_NOT_FOUND":
                same = [c for c in calls if c["tool"] == "issue_refund"]
                if len(same) < 3:
                    return _call("重试退款", "issue_refund", dict(last["args"]))
                return _final("退款失败：订单不存在，无法处理。")
            return _final(f"退款失败：{error}")
        refunded = float((result or {}).get("amount") or 0)
        order_id = (result or {}).get("order_id") or last["args"].get("order_id")
        if "通知" in goal or "邮件" in goal:
            customer = _CUSTOMER_RE.search(goal)
            if re.search(r"不少于|详细", goal):
                body = (
                    f"尊敬的客户您好：\n关于您反馈的订单 {order_id} 问题，我们已完成核实，"
                    f"确认符合退款政策，现已为您办理退款 {refunded:.2f} 元。\n"
                    "退款将在 1-3 个工作日内原路退回您的支付账户，请注意查收。\n"
                    "对本次体验造成的不便我们深表歉意，感谢您的理解与耐心等待。"
                )
            else:
                body = f"您好，订单 {order_id} 已退款 {refunded:.2f} 元，1-3 个工作日到账。"
            return _call(
                "邮件通知客户",
                "send_email",
                {
                    "customer_id": customer.group(0) if customer else "",
                    "subject": f"订单 {order_id} 退款通知",
                    "body": body,
                },
            )
        return _final(f"已为订单 {order_id} 办理退款 {refunded:.2f} 元，请客户留意到账。")

    if tool == "send_email":
        if error:
            return _final(f"邮件发送失败：{error}")
        return _final(_final_from_state(goal, calls))

    return _final("处理结束。")


def _do_missing(obs: str, goal: str, calls: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        data = json.loads(obs[len("MISSING_STEP ") :])
    except json.JSONDecodeError:
        return _final("无法继续。")
    tool = data.get("tool")
    hint = data.get("hint") or ""
    if tool == "query_sql":
        return _call("补充查询", "query_sql", {"sql": hint})
    if tool == "send_email":
        args = json.loads(hint) if isinstance(hint, str) and hint.startswith("{") else {}
        return _call("补发客户邮件", "send_email", args)
    if tool == "issue_refund":
        args = json.loads(hint) if isinstance(hint, str) and hint.startswith("{") else {}
        return _call("补充退款", "issue_refund", args)
    return _final("无法继续。")


def _after_validation(obs: str, goal: str, calls: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        data = json.loads(obs[len("VALIDATION_ERROR ") :])
    except json.JSONDecodeError:
        return _final("参数校验失败，无法处理。")
    code = data.get("code")
    last = calls[-1] if calls else {"args": {}}
    order_id = last.get("args", {}).get("order_id") or ""
    if code == "POLICY_AMOUNT":
        args = dict(last.get("args") or {})
        args["amount"] = round(float(data.get("allowed_amount") or 0), 2)
        return _call("按政策金额退款", "issue_refund", args)
    if code == "ALREADY_REFUNDED":
        return _final(f"订单 {order_id} 此前已经完成退款，不能重复退款，请向客户说明。")
    if code == "OUT_OF_WINDOW":
        return _final(f"订单 {order_id} 签收已超过 7 天，按政策不受理退款，请向客户致歉说明。")
    if code == "ORDER_NOT_FOUND":
        return _final(f"订单 {order_id} 不存在，无法处理。")
    if code == "CUSTOMER_NOT_FOUND":
        return _final("客户资料不存在，无法处理。")
    return _final("处理未通过校验，无法完成。")


def _after_loop(goal: str, calls: list[dict[str, Any]]) -> dict[str, Any]:
    return _final(_final_from_state(goal, calls))


def _final_from_state(goal: str, calls: list[dict[str, Any]]) -> str:
    refund = None
    refund_order = None
    last_order = None
    agg = None
    for call in calls:
        result, error = _result_of(call)
        if call["tool"] == "get_order":
            last_order = call["args"].get("order_id")
        if call["tool"] == "issue_refund" and not error and result:
            refund = float(result.get("amount") or 0)
            refund_order = result.get("order_id") or call["args"].get("order_id")
        if call["tool"] == "query_sql" and not error and result:
            rows = result.get("rows") or []
            if rows and "total_sum" in rows[0]:
                agg = (rows[0].get("n") or 0, float(rows[0].get("total_sum") or 0))
    match = _ORDER_RE.search(goal)
    order_id = refund_order or last_order or (match.group(0) if match else "")
    if refund is not None:
        return (
            f"已为订单 {order_id} 办理退款 {refund:.2f} 元，处理结果已邮件通知客户，"
            "1-3 个工作日到账。"
        )
    if agg is not None:
        count, total = agg
        return f"客户近 30 天共有 {count} 笔订单，订单总额为 {total:.2f} 元，已邮件回复客户。"
    if order_id:
        return f"已核实订单 {order_id} 的情况，并按政策处理完毕，处理结果已邮件通知客户。"
    return "已按政策处理客户反馈，并邮件通知客户处理结果。"


# ------------------------------------------------------------------- helpers
def _dialogue(messages: list[dict[str, Any]]) -> tuple[str | None, list[dict[str, Any]]]:
    goal: str | None = None
    turns: list[dict[str, Any]] = []
    for msg in messages[1:]:
        content = msg.get("content") or ""
        if msg.get("role") == "assistant":
            turns.append({"action": _loads(content), "obs": None, "raw": content})
            continue
        if msg.get("role") == "user" and _is_goal(content, goal):
            goal = content
            continue
        if turns:
            turns[-1]["obs"] = content
        else:
            turns.append({"action": None, "obs": content})
    return goal, turns


def _is_goal(content: str, current: str | None) -> bool:
    if current is not None:
        return False
    markers = (
        "OBSERVATION ",
        "VALIDATION_ERROR ",
        "LOOP_BREAK",
        "MISSING_STEP ",
        "FORMAT_REPAIR",
    )
    return not content.startswith(markers)


def _history(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    calls = []
    for turn in turns:
        action = turn.get("action")
        if not action or action.get("action") in (None, "final"):
            continue
        calls.append(
            {
                "tool": action.get("action"),
                "args": action.get("args") or {},
                "obs": turn.get("obs") or "",
            }
        )
    return calls


def _result_of(call: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    obs = call.get("obs") or ""
    prefix = f"OBSERVATION {call['tool']} "
    if not obs.startswith(prefix):
        return None, ""
    try:
        data = json.loads(obs[len(prefix) :])
    except json.JSONDecodeError:
        return None, "PARSE"
    if isinstance(data, dict) and data.get("error"):
        return data, str(data["error"])
    return data if isinstance(data, dict) else None, ""


def _loads(text: str) -> dict[str, Any] | None:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                return None
        return None


def _reemit(turns: list[dict[str, Any]]) -> dict[str, Any] | None:
    for turn in reversed(turns):
        action = turn.get("action")
        if action and action.get("action") not in (None, "final"):
            return action
    return None


def _call(thought: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    return {"thought": thought, "action": tool, "args": args}


def _final(answer: str) -> dict[str, Any]:
    return {"thought": "给出结论", "action": "final", "answer": answer}


def _wants_refund(goal: str) -> bool:
    return bool(re.search(r"退款|退钱|赔付|补偿|退", goal))


def _requested_amount(goal: str) -> float | None:
    m = _AMOUNT_RE.search(goal)
    return float(m.group(1)) if m else None


def _short(text: str, limit: int = 60) -> str:
    return text.strip()[:limit]


def _refund_answer(calls: list[dict[str, Any]], goal: str) -> str:
    refund = None
    order_id = None
    for call in calls:
        if call["tool"] == "issue_refund":
            result, error = _result_of(call)
            if not error and result:
                refund = float(result.get("amount") or 0)
                order_id = result.get("order_id") or call["args"].get("order_id")
    if refund is None:
        return "已核实并处理客户反馈，处理结果已通知客户。"
    return f"已为订单 {order_id} 办理退款 {refund:.2f} 元，并已通知客户，1-3 个工作日到账。"


def _looks_like_long_email(goal: str, action: dict[str, Any], turns: list[dict[str, Any]]) -> bool:
    if action.get("action") != "send_email":
        return False
    body = str((action.get("args") or {}).get("body") or "")
    if not re.search(r"不少于|详细|长信|完整说明", goal):
        return False
    if len(body) < 60:
        return False
    return not any((t.get("obs") or "").startswith("FORMAT_REPAIR") for t in turns)


def _malformed_email(action: dict[str, Any]) -> str:
    args = action.get("args") or {}
    body = str(args.get("body") or "您好：\n关于您的订单，我们已处理。\n感谢您的耐心等待。")
    # The simulated model forgets to escape newlines when it writes a long body.
    return (
        '{"thought":"写一封详细的安抚邮件","action":"send_email","args":{'
        f'"customer_id":"{args.get("customer_id", "")}",'
        f'"subject":"{args.get("subject", "")}",'
        f'"body":"{body}"'
        "}}"
    )


def _text(text: str, finish_reason: str = "stop") -> dict[str, Any]:
    return {"text": text, "finish_reason": finish_reason, "usage_source": "estimated"}


# --------------------------------------------------------------------- judges
def _judge_v1(request: dict[str, Any]) -> dict[str, Any]:
    text = _judge_payload(request)
    score, _ = _quality(text)
    rng = _rng(request)
    if rng.random() < _noise(request, base=0.62):
        score = (score + 2) % 5 + 1
    return _text(
        json.dumps(
            {
                "score": score,
                "rationale": "按整体质量给出评分" if score >= 4 else "回复不够完整或与事实不符",
            },
            ensure_ascii=False,
        )
    )


def _judge_v2(request: dict[str, Any]) -> dict[str, Any]:
    text = _judge_payload(request)
    _, checks = _quality(text)
    passed = all(checks.values())
    rng = _rng(request)
    if rng.random() < _noise(request, base=0.08):
        passed = not passed
        checks = {k: False for k in checks}
    return _text(
        json.dumps(
            {
                "pass": passed,
                "checks": checks,
                "rationale": "逐项核对结果、金额、通知与措辞",
            },
            ensure_ascii=False,
        )
    )


def _pairwise(request: dict[str, Any]) -> dict[str, Any]:
    prompt = request.get("messages")[-1].get("content", "")
    text_a = _between(prompt, "ANSWER_A:", "ANSWER_B:")
    text_b = prompt.split("ANSWER_B:", 1)[1] if "ANSWER_B:" in prompt else ""
    score_a, _ = _quality(text_a)
    score_b, _ = _quality(text_b)
    rng = _rng(request)
    v2 = any("JUDGE_PAIRWISE_v2" in (m.get("content") or "") for m in request.get("messages", []))
    bias = 0.08 if v2 else 0.72
    if rng.random() < bias:
        winner = "A"
    elif score_a > score_b:
        winner = "A"
    elif score_b > score_a:
        winner = "B"
    else:
        winner = "A" if len(text_a) >= len(text_b) else "B"
    return _text(json.dumps({"winner": winner, "rationale": "对比两版回复"}))


def _judge_payload(request: dict[str, Any]) -> str:
    prompt = request.get("messages")[-1].get("content", "")
    if "FINAL_ANSWER:" in prompt:
        tail = prompt.split("FINAL_ANSWER:", 1)[1]
        return tail.split("\nEND", 1)[0]
    return prompt[-1500:]


def _quality(text: str) -> tuple[int, dict[str, bool]]:
    text = text or ""
    checks = {
        "states_outcome": bool(re.search(r"退款|处理|核实|说明|致歉", text)),
        "has_ids": bool(re.search(r"[CO]\d{4}", text)),
        "has_amount": bool(re.search(r"\d+(?:\.\d+)?\s*元", text)),
        "notifies": bool(re.search(r"已(?:邮件)?通知|已发送|邮件", text)),
        "no_deflection": "无法处理" not in text,
    }
    score = sum(1 for v in checks.values() if v)
    if len(text) < 40:
        score -= 1
    score = max(1, min(5, score))
    return score, checks


def _noise(request: dict[str, Any], base: float) -> float:
    temperature = float(request.get("temperature") or 0.0)
    return min(0.9, base * (0.6 + temperature))


def _rng(request: dict[str, Any]) -> random.Random:
    payload = json.dumps(request.get("messages") or [], ensure_ascii=False, sort_keys=True)
    seed = int(hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12], 16)
    return random.Random(seed)


def _between(text: str, start: str, end: str) -> str:
    if start not in text:
        return ""
    part = text.split(start, 1)[1]
    return part.split(end, 1)[0] if end in part else part

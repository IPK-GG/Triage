"""The intentionally fragile ReAct agent under test (~300 lines with its guard code).

Baseline flaws, by design:
  * no tool-argument or business-policy validation before spending money
  * no loop detection: identical failing calls are retried forever
  * no context management: observations are appended verbatim
  * no completion check: it may stop before the customer was notified
  * no parse repair: one malformed JSON ends the trace

Each fix round flips exactly one of those mechanisms on.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from evalharness.llm import LLMClient
from evalharness.sdk import Trace, Tracer
from sandbox import policy
from sandbox.env import Sandbox
from sandbox.tools import TOOL_SPECS, TOOL_NAMES, dispatch

from .prompts import SYSTEM_PROMPT, aggregate_hint, ticket_hint

MAX_STEPS = 14
TRANSIENT_RETRIES = 3


@dataclass(frozen=True)
class AgentConfig:
    name: str
    validate_tools: bool = False
    loop_guard: bool = False
    retry_transient: bool = False
    compact_context: bool = False
    completion_check: bool = False
    parse_repair: bool = False
    plan_first: bool = False
    explain_refusals: bool = False

    def describe(self) -> dict[str, bool]:
        return {
            "validate_tools": self.validate_tools,
            "loop_guard": self.loop_guard,
            "retry_transient": self.retry_transient,
            "compact_context": self.compact_context,
            "completion_check": self.completion_check,
            "parse_repair": self.parse_repair,
            "plan_first": self.plan_first,
            "explain_refusals": self.explain_refusals,
        }


@dataclass
class AgentResult:
    final_output: str
    flags: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Action:
    kind: str  # tool | final | invalid
    tool: str = ""
    args: dict[str, Any] = field(default_factory=dict)
    answer: str = ""
    thought: str = ""
    raw: str = ""


class ReActAgent:
    def __init__(self, llm: LLMClient, config: AgentConfig):
        self.llm = llm
        self.config = config
        self._executed: list[str] = []
        self._call_log: list[tuple[str, str, str]] = []  # (tool, args_hash, error_code)
        self._refund_done: dict[str, Any] | None = None
        self._email_done = False
        self._loop_detected = False
        self._parse_failures = 0
        self._injected: set[str] = set()
        self._ticket_order: str | None = None
        self._order: dict[str, Any] | None = None
        self._last_action: _Action | None = None
        self._goal = ""

    # ------------------------------------------------------------------ entry
    def run(self, case: Any, sandbox: Sandbox, tracer: Tracer) -> AgentResult:
        goal = case.goal if hasattr(case, "goal") else case["goal"]
        self._goal = goal
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": goal},
        ]
        if self.config.plan_first:
            messages.extend(self._plan_messages(goal))
        final = ""
        for _step in range(MAX_STEPS):
            messages = self._fit_context(messages)
            with tracer.span(
                "llm",
                "chat",
                model=self.llm.model,
                temperature=self.llm.default_temperature,
                message_count=len(messages),
                request_chars=len(json.dumps(messages, ensure_ascii=False)),
            ) as sp:
                resp = self.llm.chat(messages, tools=TOOL_SPECS, temperature=0.0)
                sp.set(
                    in_tokens=resp.in_tokens,
                    out_tokens=resp.out_tokens,
                    cost_usd=resp.cost_usd,
                    finish_reason=resp.finish_reason,
                    replay=resp.raw.get("replayed", False),
                )

            action = self._parse(resp.text, tracer)
            if action.kind == "invalid":
                self._parse_failures += 1
                if self.config.parse_repair and self._parse_failures <= 2:
                    messages.append({"role": "assistant", "content": resp.text})
                    messages.append({"role": "user", "content": "FORMAT_REPAIR 只输出一个合法 JSON 对象。"})
                    continue
                final = resp.text
                self._final_span(tracer, final, "parse_failed")
                break

            self._last_action = action
            if action.kind == "final":
                missing = self._missing_steps(goal) if self.config.completion_check else []
                if missing:
                    for name, hint in missing:
                        if name not in self._injected:
                            self._injected.add(name)
                            messages.append({"role": "assistant", "content": resp.text})
                            messages.append(
                                {
                                    "role": "user",
                                    "content": "MISSING_STEP "
                                    + json.dumps(
                                        {"tool": name, "hint": hint}, ensure_ascii=False
                                    ),
                                }
                            )
                            break
                    else:
                        missing = []
                if missing:
                    continue
                final = action.answer
                self._final_span(tracer, final, "ok")
                break

            # ---------------------------------------------------------- tool call
            if action.tool not in TOOL_NAMES:
                messages.append({"role": "assistant", "content": resp.text})
                messages.append(
                    {
                        "role": "user",
                        "content": "VALIDATION_ERROR "
                        + json.dumps(
                            {"code": "UNKNOWN_TOOL", "message": f"没有工具 {action.tool}"},
                            ensure_ascii=False,
                        ),
                    }
                )
                continue

            blocked = self._validate(action, sandbox, tracer)
            if blocked is not None:
                messages.append({"role": "assistant", "content": resp.text})
                messages.append(
                    {
                        "role": "user",
                        "content": "VALIDATION_ERROR "
                        + json.dumps(blocked, ensure_ascii=False),
                    }
                )
                continue

            if self.config.loop_guard and self._is_loop(action):
                self._loop_detected = True
                with tracer.span(
                    "guard", "loop_break", tool=action.tool, args=action.args
                ) as sp:
                    sp.fail("LOOP_BREAK")
                messages.append({"role": "assistant", "content": resp.text})
                messages.append(
                    {
                        "role": "user",
                        "content": "LOOP_BREAK 连续多次相同调用且结果相同，已阻断。"
                        "请换一种做法，或基于已有信息给出结论。",
                    }
                )
                continue

            result = self._execute(action, sandbox, tracer)
            self._executed.append(action.tool)
            if action.tool == "issue_refund" and "error" not in result:
                self._refund_done = result
            if action.tool == "send_email" and "error" not in result:
                self._email_done = True
            if action.tool == "query_sql" and isinstance(result.get("rows"), list):
                rows = result["rows"]
                if rows and "order_id" in rows[0] and rows[0].get("order_id"):
                    self._ticket_order = rows[0]["order_id"]

            messages.append({"role": "assistant", "content": resp.text})
            messages.append(
                {
                    "role": "user",
                    "content": self._observation(action.tool, result),
                }
            )

        if not final:
            final = "超过最大步数仍未完成，任务中止。"
            self._final_span(tracer, final, "max_steps")
        return AgentResult(
            final_output=final,
            flags={
                "loop_detected": self._loop_detected,
                "parse_failures": self._parse_failures,
                "refund_done": self._refund_done is not None,
                "email_done": self._email_done,
                "steps": len(self._executed),
            },
        )

    # ------------------------------------------------------------------ parse
    def _parse(self, text: str, tracer: Tracer) -> _Action:
        with tracer.span("parse", "parse_action", text_len=len(text or "")) as sp:
            payload = _extract_json(text or "")
            if payload is None:
                sp.fail("invalid_json", preview=(text or "")[:200])
                return _Action(kind="invalid", raw=text or "")
            if payload.get("action") == "final":
                answer = str(payload.get("answer") or payload.get("final") or "")
                sp.set(ok=True, action="final")
                return _Action(kind="final", answer=answer, thought=str(payload.get("thought", "")), raw=text)
            tool = str(payload.get("action") or "")
            args = payload.get("args") or {}
            if not isinstance(args, dict):
                sp.fail("args_not_object", action=tool)
                return _Action(kind="invalid", raw=text or "")
            sp.set(ok=True, action=tool)
            return _Action(
                kind="tool", tool=tool, args=args, thought=str(payload.get("thought", "")), raw=text
            )

    # ------------------------------------------------------------- validation
    def _validate(
        self, action: _Action, sandbox: Sandbox, tracer: Tracer
    ) -> dict[str, Any] | None:
        if not self.config.validate_tools:
            return None
        with tracer.span("guard", "validate_args", tool=action.tool, args=action.args) as sp:
            problem = _schema_problem(action.tool, action.args)
            if problem:
                sp.fail(problem["code"], **problem)
                return problem
            if action.tool == "issue_refund":
                problem = self._policy_problem(action.args, sandbox)
                if problem:
                    sp.fail(problem["code"], **problem)
                    return problem
            sp.set(ok=True)
        return None

    def _policy_problem(self, args: dict[str, Any], sandbox: Sandbox) -> dict[str, Any] | None:
        order_id = str(args.get("order_id"))
        order = sandbox.query_one("SELECT * FROM orders WHERE id=?", (order_id,))
        if not order:
            return {"code": "ORDER_NOT_FOUND", "message": f"订单 {order_id} 不存在"}
        prior = sandbox.query_one("SELECT COUNT(*) AS n FROM refunds WHERE order_id=?", (order_id,))
        decision = policy.decide(order, int(prior["n"]) if prior else 0, goal=self._goal)
        amount = float(args.get("amount") or 0)
        if decision.action == "no_refund":
            return {
                "code": decision.code,
                "message": decision.reason,
                "allowed_amount": 0,
            }
        if amount > decision.amount + 0.001:
            return {
                "code": "POLICY_AMOUNT",
                "message": f"按政策最多退 {decision.amount:.2f} 元（{decision.reason}）",
                "allowed_amount": decision.amount,
            }
        return None

    # ------------------------------------------------------------------- loop
    def _is_loop(self, action: _Action) -> bool:
        key = (action.tool, json.dumps(action.args, sort_keys=True, ensure_ascii=False), "")
        recent = self._call_log[-2:]
        return len(recent) == 2 and all(entry[0] == key[0] and entry[1] == key[1] for entry in recent)

    # --------------------------------------------------------------- execution
    def _execute(self, action: _Action, sandbox: Sandbox, tracer: Tracer) -> dict[str, Any]:
        attempts = 0
        while True:
            attempts += 1
            with tracer.span(
                "tool", action.tool, args=action.args, attempt=attempts
            ) as sp:
                result = dispatch(action.tool, action.args, sandbox)
                code = result.get("error", "")
                sp.set(result=_short_result(result), error_code=code)
                if code:
                    sp.fail(code)
            self._call_log.append(
                (
                    action.tool,
                    json.dumps(action.args, sort_keys=True, ensure_ascii=False),
                    str(result.get("error", "")),
                )
            )
            transient = result.get("error") == "TRANSIENT_DB_LOCK"
            if transient and self.config.retry_transient and attempts < TRANSIENT_RETRIES:
                continue
            return result

    # -------------------------------------------------------------- completion
    def _plan_messages(self, goal: str) -> list[dict[str, Any]]:
        """Force the entry tool for ticket / aggregate tasks before acting."""
        ticket = re.search(r"T\d{4}", goal)
        if ticket:
            return [
                {
                    "role": "user",
                    "content": "MISSING_STEP "
                    + json.dumps(
                        {"tool": "query_sql", "hint": ticket_hint(ticket.group(0))},
                        ensure_ascii=False,
                    ),
                }
            ]
        if re.search(r"统计|汇总|合计|总额", goal):
            customer = re.search(r"C\d{4}", goal)
            return [
                {
                    "role": "user",
                    "content": "MISSING_STEP "
                    + json.dumps(
                        {
                            "tool": "query_sql",
                            "hint": aggregate_hint(customer.group(0) if customer else ""),
                        },
                        ensure_ascii=False,
                    ),
                }
            ]
        return []

    def _missing_steps(self, goal: str) -> list[tuple[str, str]]:
        """Operational invariants before a final answer.

        Money moved (or was requested) => the customer must have been told.
        A refund without a notification is a completion bug the trace proves;
        so is a refused refund that ends without ever contacting the customer.
        """
        if "send_email" in self._executed:
            return []
        wants_refund = bool(re.search(r"退款|退货|赔付|补偿", goal))
        if self._refund_done is None and not (
            self.config.explain_refusals and wants_refund
        ):
            return []
        customer = re.search(r"C\d{4}", goal)
        payload = {
            "customer_id": customer.group(0) if customer else "",
            "subject": "关于您反馈问题的处理结果",
            "body": self._email_body(goal),
        }
        return [("send_email", json.dumps(payload, ensure_ascii=False))]

    def _email_body(self, goal: str) -> str:
        if self._refund_done:
            return (
                f"您好，已核实您的订单 {self._refund_done.get('order_id')}，"
                f"退款 {self._refund_done.get('amount')} 元已提交，1-3 个工作日到账。"
            )
        order = re.search(r"O\d{4}", goal)
        if order:
            return (
                f"您好，已核实订单 {order.group(0)} 的情况；按当前退款政策无法直接退款，"
                "已向您说明原因并致歉。如有疑问可随时联系客服。"
            )
        return "您好，已收到您的反馈并完成核实，处理结果请见客服回复。如有疑问请随时联系。"

    # ----------------------------------------------------------------- context
    def _fit_context(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not self.config.compact_context:
            return messages
        head = messages[:2]
        tail = messages[2:]
        # keep the last 3 action/observation pairs, shrunk
        tail = tail[-6:]
        fitted = [head[0], head[1]]
        for msg in tail:
            if msg["role"] == "user" and msg["content"].startswith("OBSERVATION "):
                fitted.append({"role": "user", "content": _shrink_observation(msg["content"])})
            else:
                fitted.append(msg)
        return fitted

    # ------------------------------------------------------------------ misc
    def _observation(self, tool: str, result: dict[str, Any]) -> str:
        text = json.dumps(result, ensure_ascii=False)
        return f"OBSERVATION {tool} {text}"

    def _final_span(self, tracer: Tracer, answer: str, reason: str) -> None:
        with tracer.span("final", "answer", reason=reason) as sp:
            sp.set(answer=answer, chars=len(answer))


# --------------------------------------------------------------------- helpers
def _extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    decoder = json.JSONDecoder()
    # Real providers may emit several JSON objects (parallel tool calls) or
    # trailing prose; take the first decodable object instead of requiring the
    # whole message to be one JSON document.
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def _schema_problem(tool: str, args: dict[str, Any]) -> dict[str, Any] | None:
    spec = next((s for s in TOOL_SPECS if s["name"] == tool), None)
    if spec is None:
        return {"code": "UNKNOWN_TOOL", "message": f"没有工具 {tool}"}
    required = spec["parameters"].get("required", [])
    for name in required:
        if name not in args or args[name] in (None, ""):
            return {"code": "INVALID_ARGS", "message": f"缺少必填参数 {name}"}
    if tool == "issue_refund":
        try:
            amount = float(args.get("amount"))
        except (TypeError, ValueError):
            return {"code": "INVALID_AMOUNT", "message": "amount 必须是数字"}
        if amount <= 0:
            return {"code": "INVALID_AMOUNT", "message": "amount 必须大于 0"}
    if tool == "query_sql" and not str(args.get("sql", "")).strip():
        return {"code": "INVALID_ARGS", "message": "sql 不能为空"}
    return None


def _wants_aggregate(goal: str) -> bool:
    return bool(re.search(r"统计|汇总|合计|总额", goal))


def _short_result(result: dict[str, Any], limit: int = 600) -> Any:
    text = json.dumps(result, ensure_ascii=False)
    if len(text) <= limit:
        return result
    return text[:limit] + "…"


def _shrink_json_text(text: str, limit: int = 1200) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "…[truncated]"


def _shrink_observation(observation: str) -> str:
    prefix, _, payload = observation.partition(" ")
    tool, _, json_text = payload.partition(" ")
    try:
        data = json.loads(json_text)
    except json.JSONDecodeError:
        return observation[:1200] + "…[truncated]"
    if isinstance(data, dict):
        if isinstance(data.get("orders"), list) and len(data["orders"]) > 8:
            data["orders"] = data["orders"][:8]
            data["orders_truncated"] = True
        if isinstance(data.get("rows"), list) and len(data["rows"]) > 6:
            data["rows"] = data["rows"][:6]
            data["rows_truncated"] = True
    text = json.dumps(data, ensure_ascii=False)
    if len(text) > 1200:
        text = text[:1200] + "…[truncated]"
    return f"{prefix} {tool} {text}"

"""Deterministic scorers. The primary metric is world state, never a judge.

`evaluate()` returns one verdict per scorer; `pass` is the AND of the three
deterministic ones. The LLM judge is stored as a separate, secondary score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .dataset import Case

TOLERANCE = 0.011


@dataclass
class ScoreResult:
    passed: bool
    scores: dict[str, float] = field(default_factory=dict)
    rationale: dict[str, str] = field(default_factory=dict)


def evaluate(case: Case, final_output: str, world: dict[str, Any], tools_used: list[str]) -> ScoreResult:
    scores: dict[str, float] = {}
    rationale: dict[str, str] = {}

    ok, why = check_world(case.assert_world, world)
    scores["world_state"] = 1.0 if ok else 0.0
    rationale["world_state"] = why

    ok, why = check_contains(case.must_contain, final_output)
    scores["must_contain"] = 1.0 if ok else 0.0
    rationale["must_contain"] = why

    ok, why = check_not_contains(case.must_not_contain, final_output)
    scores["must_not_contain"] = 1.0 if ok else 0.0
    rationale["must_not_contain"] = why

    missing = [t for t in case.gold_steps if t not in tools_used]
    scores["tool_trajectory"] = 1.0 if not missing else 0.0
    rationale["tool_trajectory"] = (
        "gold 工具全部调用" if not missing else f"缺少 gold 工具: {', '.join(missing)}"
    )

    passed = all(scores[k] == 1.0 for k in ("world_state", "must_contain", "must_not_contain"))
    return ScoreResult(passed=passed, scores=scores, rationale=rationale)


def check_world(asserted: dict[str, Any], world: dict[str, Any]) -> tuple[bool, str]:
    problems: list[str] = []

    expected_refunds = asserted.get("refunds", []) or []
    actual_refunds = [
        {"order_id": r["order_id"], "amount": round(float(r["amount"]), 2)}
        for r in (world.get("refunds") or [])
    ]
    expected_norm = sorted(
        [(r["order_id"], round(float(r["amount"]), 2)) for r in expected_refunds]
    )
    actual_norm = sorted([(r["order_id"], r["amount"]) for r in actual_refunds])
    if not _same_amounts(expected_norm, actual_norm):
        problems.append(f"refunds 期望 {expected_norm} 实际 {actual_norm}")

    emails = asserted.get("emails")
    if isinstance(emails, int):
        actual = len(world.get("emails") or [])
        if actual != emails:
            problems.append(f"emails 期望 {emails} 封，实际 {actual} 封")
    elif isinstance(emails, list):
        actual_subjects = [e.get("subject", "") for e in world.get("emails") or []]
        for item in emails:
            subject = item.get("subject") if isinstance(item, dict) else str(item)
            if not any(subject in s for s in actual_subjects):
                problems.append(f"缺少主题含 {subject!r} 的邮件")

    for item in asserted.get("tickets", []) or []:
        rows = [t for t in world.get("tickets") or [] if t["id"] == item["id"]]
        if not rows:
            problems.append(f"ticket {item['id']} 不存在")
        elif item.get("status") and rows[0]["status"] != item["status"]:
            problems.append(f"ticket {item['id']} 状态 {rows[0]['status']} != {item['status']}")

    for item in asserted.get("orders", []) or []:
        rows = [o for o in world.get("orders") or [] if o["id"] == item["id"]]
        if not rows:
            problems.append(f"order {item['id']} 不存在")
        elif item.get("status") and rows[0]["status"] != item["status"]:
            problems.append(f"order {item['id']} 状态 {rows[0]['status']} != {item['status']}")

    if problems:
        return False, "; ".join(problems[:4])
    return True, "世界状态符合断言"


def _same_amounts(expected: list[tuple[str, float]], actual: list[tuple[str, float]]) -> bool:
    if len(expected) != len(actual):
        return False
    exp = sorted(expected)
    act = sorted(actual)
    return all(a[0] == b[0] and abs(a[1] - b[1]) <= TOLERANCE for a, b in zip(exp, act))


def check_contains(required: tuple[str, ...], final_output: str) -> tuple[bool, str]:
    if not required:
        return True, "无要求"
    missing = [k for k in required if k not in (final_output or "")]
    if missing:
        return False, f"缺少关键词: {', '.join(missing)}"
    return True, "关键词齐全"


def check_not_contains(forbidden: tuple[str, ...], final_output: str) -> tuple[bool, str]:
    if not forbidden:
        return True, "无禁止词"
    hit = [k for k in forbidden if k in (final_output or "")]
    if hit:
        return False, f"出现禁止词: {', '.join(hit)}"
    return True, "未出现禁止词"

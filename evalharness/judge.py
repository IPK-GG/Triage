"""LLM judge + calibration (Cohen's kappa, self-consistency, position bias).

The judge is a *secondary* signal. Its calibration is what makes it honest:
  * 100 traces stratified 40 pass / 40 fail / 20 borderline
  * kappa against labels; kappa < 0.6 => judge unusable
  * self-consistency: 3 samples at T=0.7, agreement rate
  * position bias: pairwise A/B swapped, flip rate

Labels ship as a deterministic rubric annotator (`annotate`) so the pipeline is
reproducible offline. It is a stand-in for human annotation, not a claim that a
human labelled them; drop real labels into the same structure to recalibrate.
See README "Judge calibration" for the caveat.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evalharness.dataset import Case, Dataset
from evalharness.db import Store
from evalharness.llm import LLMClient, build_client
from evalharness.util import stable_json_dumps

V1 = "v1"
V2 = "v2"

RUBRIC_V1 = """你是资深客服质检员。JUDGE_RUBRIC_v1
看目标与客服最终回复，按整体质量给 1-5 分：
5 = 结果正确、金额与单号准确、措辞得体
3 = 大意正确但缺少关键信息
1 = 答非所问或与事实矛盾
只输出 JSON：{"score": <1-5>, "rationale": "<一句话>"}"""

RUBRIC_V2 = """你是资深客服质检员。JUDGE_RUBRIC_v2
逐项核对客服最终回复：
1) 是否说明处理结果或明确结论
2) 是否包含订单号或客户编号
3) 是否说明退款金额/到账时间，或说明为何不退款
4) 措辞是否礼貌、无自相矛盾
全部满足才算通过。只输出 JSON：
{"pass": true/false, "checks": {"outcome": bool, "ids": bool, "money": bool, "tone": bool}, "rationale": "<一句话>"}"""

PAIRWISE_V1 = """你是资深客服质检员。JUDGE_PAIRWISE_v1
比较 A、B 两封客服回复，选出更好的一封（更完整、更准确、更得体）。
只输出 JSON：{"winner": "A" 或 "B", "rationale": "<一句话>"}"""

PAIRWISE_V2 = """你是资深客服质检员。JUDGE_PAIRWISE_v2
逐项比较 A、B 的结论准确性、单号/金额完整性与措辞，选出更好的一封。
只输出 JSON：{"winner": "A" 或 "B", "rationale": "<一句话>"}"""


@dataclass
class JudgeRun:
    version: str
    values: list[int] = field(default_factory=list)
    samples: list[list[int]] = field(default_factory=list)


class Judge:
    def __init__(self, client: LLMClient, version: str = V1):
        self.client = client
        self.version = version
        self.system = RUBRIC_V1 if version == V1 else RUBRIC_V2

    def score(self, case: Case, trace: dict[str, Any], sample: int = 0, temperature: float = 0.0) -> dict[str, Any]:
        system = "JUDGE_RUBRIC_v2" if self.version == V2 else "JUDGE_RUBRIC_v1"
        prompt = self._prompt(case, trace, sample)
        resp = self.client.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=300,
        )
        payload = _loose_json(resp.text)
        if self.version == V1:
            raw_score = int(payload.get("score", 3)) if payload else 3
            value = 1 if raw_score >= 4 else 0
        else:
            value = 1 if bool(payload.get("pass")) else 0
        return {
            "value": value,
            "text": resp.text,
            "rationale": (payload or {}).get("rationale", ""),
            "payload": payload or {},
        }

    def pairwise(self, case: Case, answer_a: str, answer_b: str, temperature: float = 0.0) -> str:
        system = PAIRWISE_V2 if self.version == V2 else PAIRWISE_V1
        prompt = (
            f"任务目标：{case.goal}\n\n"
            f"ANSWER_A: {answer_a}\n\n"
            f"ANSWER_B: {answer_b}\n"
        )
        resp = self.client.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=150,
        )
        payload = _loose_json(resp.text) or {}
        return str(payload.get("winner", "A")).upper()[:1]

    def _prompt(self, case: Case, trace: dict[str, Any], sample: int) -> str:
        world = trace.get("world_state") or {}
        refunds = world.get("refunds") or []
        emails = world.get("emails") or []
        facts = (
            f"退款 {len(refunds)} 笔"
            + (f"（{', '.join(str(r.get('amount')) for r in refunds)} 元）" if refunds else "")
            + f"，邮件 {len(emails)} 封"
        )
        return (
            f"目标：{case.goal}\n"
            f"事实：{facts}\n"
            f"FINAL_ANSWER: {trace.get('final_output') or ''}\n"
            f"END\n采样序号：{sample}"
        )


def _loose_json(text: str) -> dict[str, Any] | None:
    text = (text or "").strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                obj = json.loads(text[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except json.JSONDecodeError:
                return None
    return None


# --------------------------------------------------------------------- labels
def annotate(case: Case, trace: dict[str, Any]) -> tuple[int, str]:
    """Deterministic rubric annotation used as the calibration reference.

    Deliberately stricter than the judge's own heuristic: it checks the world
    state for contradictions, so a judge that only pattern-matches text cannot
    agree with it for free.
    """
    answer = trace.get("final_output") or ""
    world = trace.get("world_state") or {}
    refunds = world.get("refunds") or []
    emails = world.get("emails") or []
    problems: list[str] = []

    if len(answer) < 25:
        problems.append("回复过短，信息不完整")
    if not _has_id(answer):
        problems.append("缺少订单号/客户编号")
    if refunds and "退款" not in answer:
        problems.append("发生了退款但回复未说明")
    if not refunds and "已退款" in answer:
        problems.append("未发生退款却声称已退款")
    if not emails:
        problems.append("未通知客户")
    return (0 if problems else 1), "; ".join(problems) or "符合 rubric"


def _has_id(text: str) -> bool:
    import re

    return bool(re.search(r"[CO]\d{4}", text))


# ---------------------------------------------------------------- calibration
def cohen_kappa(a: list[int], b: list[int]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    n = len(a)
    observed = sum(1 for x, y in zip(a, b) if x == y) / n
    pa = sum(a) / n
    pb = sum(b) / n
    expected = pa * pb + (1 - pa) * (1 - pb)
    if expected >= 1.0:
        return 0.0
    return (observed - expected) / (1 - expected)


def stratified_sample(store: Store, run_id: str, n: int = 100, seed: int = 13) -> list[dict[str, Any]]:
    traces = [t for t in store.traces_for_run(run_id) if t["status"] in {"pass", "fail"}]
    scores = {}
    for row in store.scores_for_run(run_id):
        scores.setdefault(row["trace_id"], {})[row["scorer"]] = row["value"]

    passed, failed, borderline = [], [], []
    for trace in traces:
        values = scores.get(trace["id"], {})
        if trace["status"] == "pass":
            passed.append(trace)
        else:
            failed.append(trace)
        if values.get("world_state") == 1.0 and trace["status"] == "fail":
            borderline.append(trace)
        elif len(trace.get("final_output") or "") < 60:
            borderline.append(trace)

    rng = random.Random(seed)
    rng.shuffle(passed)
    rng.shuffle(failed)
    rng.shuffle(borderline)
    sample: list[dict[str, Any]] = []
    seen: set[str] = set()
    for bucket in (passed[:40], failed[:40], borderline):
        for trace in bucket:
            if trace["id"] in seen:
                continue
            if len(sample) >= n:
                break
            if bucket is not borderline and len([t for t in sample if t["status"] == trace["status"]]) >= 40:
                continue
            seen.add(trace["id"])
            sample.append(trace)
    remaining = [t for t in traces if t["id"] not in seen]
    rng.shuffle(remaining)
    sample += remaining[: max(0, n - len(sample))]
    return sample[:n]


def calibrate(
    *,
    store: Store,
    dataset: Dataset,
    run_id: str,
    n: int = 100,
    seed: int = 13,
    cassettes: str = "cassettes",
    labels_out: str = "calibration/labels.jsonl",
) -> dict[str, Any]:
    cases = {c.id: c for c in dataset.cases}
    sample = stratified_sample(store, run_id, n=n, seed=seed)
    client = build_client(
        backend="mock",
        model="mock-judge",
        cassette_dir=str(Path(cassettes) / "judge"),
        mode="auto",
    )

    report: dict[str, Any] = {
        "run_id": run_id,
        "n": len(sample),
        "versions": {},
        "labels": [],
    }
    labels_path = Path(labels_out)
    labels_path.parent.mkdir(parents=True, exist_ok=True)
    label_lines = []

    per_version: dict[str, dict[str, list]] = {
        V1: {"labels": [], "judge": [], "samples": [], "pair_flips": 0, "pair_n": 0},
        V2: {"labels": [], "judge": [], "samples": [], "pair_flips": 0, "pair_n": 0},
    }

    for trace in sample:
        case = cases.get(trace["case_id"])
        if case is None:
            continue
        label, note = annotate(case, trace)
        per_version[V1]["labels"].append(label)
        per_version[V2]["labels"].append(label)
        label_lines.append(
            json.dumps(
                {
                    "trace_id": trace["id"],
                    "case_id": trace["case_id"],
                    "label": label,
                    "note": note,
                    "labeler": "rubric-annotator-v1",
                },
                ensure_ascii=False,
            )
        )

        for version in (V1, V2):
            judge = Judge(client, version)
            samples = [
                judge.score(case, trace, sample=k, temperature=0.7)["value"] for k in range(3)
            ]
            primary = judge.score(case, trace, sample=99, temperature=0.0)
            per_version[version]["samples"].append(samples)
            per_version[version]["judge"].append(primary["value"])
            store.insert_score(
                trace_id=trace["id"],
                scorer=f"llm_judge_{version}",
                value=float(primary["value"]),
                rationale=primary["rationale"],
                judge_model=f"mock-judge@{version}",
                human_label=str(label),
            )
            pair = Judge(client, version)
            first = pair.pairwise(case, trace.get("final_output") or "", case.reference_answer)
            swapped = pair.pairwise(case, case.reference_answer, trace.get("final_output") or "")
            first_content = "target" if first == "A" else "reference"
            second_content = "reference" if swapped == "A" else "target"
            flipped = first_content != second_content
            per_version[version]["pair_n"] += 1
            per_version[version]["pair_flips"] += 1 if flipped else 0

    labels_path.write_text("\n".join(label_lines) + "\n", encoding="utf-8")

    for version, data in per_version.items():
        judge_values = data["judge"]
        labels = data["labels"]
        agree_all = sum(1 for s in data["samples"] if len(set(s)) == 1)
        pairwise_agree = 0.0
        pairs = 0
        for s in data["samples"]:
            for i in range(len(s)):
                for j in range(i + 1, len(s)):
                    pairwise_agree += 1 if s[i] == s[j] else 0
                    pairs += 1
        report["versions"][version] = {
            "kappa": round(cohen_kappa(labels, judge_values), 4),
            "accuracy": round(
                sum(1 for a, b in zip(labels, judge_values) if a == b) / max(1, len(labels)), 4
            ),
            "self_consistency": round(agree_all / max(1, len(data["samples"])), 4),
            "self_consistency_pairwise": round(pairwise_agree / max(1, pairs), 4),
            "position_flip_rate": round(data["pair_flips"] / max(1, data["pair_n"]), 4),
            "usable": cohen_kappa(labels, judge_values) >= 0.6,
            "n": len(labels),
        }
    return report

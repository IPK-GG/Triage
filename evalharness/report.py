"""Markdown reports + run diff. No web UI; tables and ASCII bars only.

The report is intentionally explicit about what is deterministic (world state)
and what is not (judge), because that distinction is the point of the project.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evalharness.attribution import CATEGORIES, summarize_run
from evalharness.dataset import Dataset
from evalharness.db import Store
from evalharness.stats import paired_bootstrap, wilson_interval
from evalharness.util import pct, percentile

BAR = "█"


@dataclass
class Metrics:
    run_id: str
    agent_version: str
    agent_key: str
    dataset_version: str
    model: str
    created_at: str
    n: int
    n_pass: int
    n_fail: int
    n_error: int
    pass_rate: float
    avg_steps: float
    tokens_per_task: float
    cost_per_task: float
    total_cost: float
    p50_latency: float
    p95_latency: float
    tool_error_rate: float
    judge: dict[str, float]


def compute_metrics(store: Store, run_id: str) -> Metrics:
    run = store.get_run(run_id)
    if run is None:
        raise KeyError(f"unknown run {run_id}")
    traces = store.traces_for_run(run_id)
    scored = [t for t in traces if t["status"] in {"pass", "fail"}]
    n_pass = sum(1 for t in traces if t["status"] == "pass")
    n_fail = sum(1 for t in traces if t["status"] == "fail")
    n_error = sum(1 for t in traces if t["status"] == "error")
    latencies = [float(t["latency_ms"] or 0) for t in scored]
    tokens = [float((t["in_tokens"] or 0) + (t["out_tokens"] or 0)) for t in scored]
    costs = [float(t["cost_usd"] or 0) for t in scored]
    steps = [float(t["steps"] or 0) for t in scored]

    tool_spans = [s for s in store.spans_for_run(run_id) if s["kind"] == "tool"]
    tool_errors = sum(1 for s in tool_spans if s["status"] == "error")

    judge: dict[str, float] = {}
    for row in store.scores_for_run(run_id):
        if row["scorer"].startswith("llm_judge"):
            judge.setdefault(row["scorer"], 0.0)
            judge[row["scorer"]] += float(row["value"])
    counts = Counter(
        row["scorer"] for row in store.scores_for_run(run_id) if row["scorer"].startswith("llm_judge")
    )
    judge = {k: v / counts[k] for k, v in judge.items()}

    return Metrics(
        run_id=run_id,
        agent_version=run["agent_version"],
        agent_key=_agent_key(run["agent_version"]),
        dataset_version=run["dataset_version"],
        model=run["model"],
        created_at=run["created_at"],
        n=len(traces),
        n_pass=n_pass,
        n_fail=n_fail,
        n_error=n_error,
        pass_rate=n_pass / len(scored) if scored else 0.0,
        avg_steps=sum(steps) / len(steps) if steps else 0.0,
        tokens_per_task=sum(tokens) / len(tokens) if tokens else 0.0,
        cost_per_task=sum(costs) / len(costs) if costs else 0.0,
        total_cost=sum(costs),
        p50_latency=percentile(latencies, 0.5),
        p95_latency=percentile(latencies, 0.95),
        tool_error_rate=tool_errors / len(tool_spans) if tool_spans else 0.0,
        judge=judge,
    )


def _agent_key(version: str) -> str:
    from agent.registry import KEY_BY_NAME

    return KEY_BY_NAME.get(version, version)


def render_report(
    *,
    store: Store,
    dataset: Dataset,
    run_id: str,
    out_path: str | Path,
    calibration: dict[str, Any] | None = None,
) -> Path:
    metrics = compute_metrics(store, run_id)
    attr = summarize_run(store, dataset, run_id)
    cases = {c.id: c for c in dataset.cases}
    traces = store.traces_for_run(run_id)
    by_family: dict[str, list[dict[str, Any]]] = {}
    for trace in traces:
        case = cases.get(trace["case_id"])
        if case:
            by_family.setdefault(case.family, []).append(trace)

    lines: list[str] = []
    lines.append(f"# eval-harness 评测报告 · `{run_id}`")
    lines.append("")
    lines.append(
        f"- Agent: `{metrics.agent_version}` · Model: `{metrics.model}` · "
        f"Dataset: `{metrics.dataset_version}`"
    )
    lines.append(f"- 创建时间: `{metrics.created_at}` · 用例数: {metrics.n}")
    lines.append("- 主指标 = 世界状态 + 关键词（全部确定性，可复现）；judge 仅作次要维度。")
    lines.append("")

    lines.append("## 1. 总览")
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("|---|---|")
    ci_low, ci_high = wilson_interval(metrics.n_pass, metrics.n_pass + metrics.n_fail)
    lines.append(
        f"| pass@1 | **{pct(metrics.n_pass, metrics.n_pass + metrics.n_fail)}** "
        f"({metrics.n_pass}/{metrics.n_pass + metrics.n_fail}) · 95% CI "
        f"[{ci_low * 100:.1f}%, {ci_high * 100:.1f}%] |"
    )
    lines.append(f"| 执行异常 | {metrics.n_error} |")
    lines.append(f"| 平均步数 | {metrics.avg_steps:.2f} |")
    lines.append(f"| 每任务 token | {metrics.tokens_per_task:,.0f} |")
    lines.append(f"| 每任务成本 | ${metrics.cost_per_task:.6f} |")
    lines.append(f"| 整轮成本 | ${metrics.total_cost:.6f} |")
    lines.append(f"| 延迟 p50 / p95 | {metrics.p50_latency:.0f} ms / {metrics.p95_latency:.0f} ms |")
    lines.append(f"| 工具错误率 | {pct(metrics.tool_error_rate * 100, 100)} |")
    lines.append("")

    lines.append("## 2. 失败归因（确定性规则，按 span 树）")
    lines.append("")
    lines.append("| 类别 | 数量 | 占比 |")
    lines.append("|---|---:|---:|")
    failures = sum(attr["counts"].values())
    for category in CATEGORIES:
        count = attr["counts"].get(category, 0)
        lines.append(f"| `{category}` | {count} | {pct(count, failures)} |")
    other = {k: v for k, v in attr["counts"].items() if k not in CATEGORIES}
    for category, count in sorted(other.items()):
        lines.append(f"| `{category}` | {count} | {pct(count, failures)} |")
    lines.append("")
    lines.append("```")
    max_count = max(attr["counts"].values()) if attr["counts"] else 1
    for category in CATEGORIES:
        count = attr["counts"].get(category, 0)
        bar = BAR * int(round(30 * count / max_count)) if max_count else ""
        lines.append(f"{category:<17s} {bar:<30s} {count:>3d}")
    lines.append("```")
    lines.append("")

    examples = [
        (trace_id, info)
        for trace_id, info in attr["per_trace"].items()
        if info["category"] not in {"none", "pass"}
    ][:5]
    if examples:
        lines.append("**样例证据**")
        lines.append("")
        for trace_id, info in examples:
            lines.append(f"- `{trace_id}` · `{info['category']}` · {info['evidence']}")
        lines.append("")

    lines.append("## 3. 分族通过率")
    lines.append("")
    lines.append("| family | n | pass | 通过率 |")
    lines.append("|---|---:|---:|---:|")
    for family in sorted(by_family):
        rows = by_family[family]
        n = len(rows)
        passed = sum(1 for t in rows if t["status"] == "pass")
        lines.append(f"| `{family}` | {n} | {passed} | {pct(passed, n)} |")
    lines.append("")

    if metrics.judge or calibration:
        lines.append("## 4. Judge 校准")
        lines.append("")
        if calibration:
            lines.append("| judge | κ | 准确率 | 自一致率 | 位置翻转率 | 可用 (κ≥0.6) |")
            lines.append("|---|---:|---:|---:|---:|---|")
            for version, data in calibration.get("versions", {}).items():
                lines.append(
                    f"| `{version}` | {data['kappa']:.3f} | {data['accuracy']:.1%} | "
                    f"{data['self_consistency']:.1%} | {data['position_flip_rate']:.1%} | "
                    f"{'是' if data['usable'] else '否'} |"
                )
            lines.append("")
            lines.append(
                "> 校准参考标签由确定性 rubric 标注器生成（`calibration/labels.jsonl`），"
                "是人工标注的可复现替身；换成真实人工标签时结论以 κ 为准。"
            )
            lines.append("")
        else:
            for scorer, value in sorted(metrics.judge.items()):
                lines.append(f"- `{scorer}` 平均分: {value:.3f}")
            lines.append("")
    else:
        lines.append("## 4. Judge 校准")
        lines.append("")
        lines.append("本轮未运行校准（`python -m evalharness calibrate --run <id>`）。")
        lines.append("")

    lines.append("## 5. 复现")
    lines.append("")
    lines.append("```bash")
    lines.append(
        f"python -m evalharness run --agent {metrics.agent_key} --dataset dataset/v1.jsonl --mode replay"
    )
    lines.append(f"python -m evalharness report --run {run_id}")
    lines.append("```")
    lines.append("")

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return path


def render_diff(
    *,
    store: Store,
    dataset: Dataset,
    base_run: str,
    head_run: str,
    out_path: str | Path,
) -> Path:
    base = compute_metrics(store, base_run)
    head = compute_metrics(store, head_run)
    base_attr = summarize_run(store, dataset, base_run)["counts"]
    head_attr = summarize_run(store, dataset, head_run)["counts"]

    families = sorted({c.family for c in dataset.cases})
    per_family: dict[str, tuple[int, int, int, int]] = {}
    for family in families:
        b = h = bn = hn = 0
        for case in dataset.cases:
            if case.family != family:
                continue
            bt = store.trace_for_case(base_run, case.id)
            ht = store.trace_for_case(head_run, case.id)
            if bt:
                bn += 1
                b += 1 if bt["status"] == "pass" else 0
            if ht:
                hn += 1
                h += 1 if ht["status"] == "pass" else 0
        per_family[family] = (b, bn, h, hn)

    delta = (head.pass_rate - base.pass_rate) * 100
    base_flags = _pass_flags(store, base_run)
    head_flags = _pass_flags(store, head_run)
    common = sorted(set(base_flags) & set(head_flags))
    ci_low, ci_high = paired_bootstrap(
        [base_flags[case_id] for case_id in common],
        [head_flags[case_id] for case_id in common],
    )
    lines = [
        f"# Run diff · `{base.agent_version}` → `{head.agent_version}`",
        "",
        f"- base: `{base_run}` (pass@1 {pct(base.n_pass, base.n_pass + base.n_fail)})",
        f"- head: `{head_run}` (pass@1 {pct(head.n_pass, head.n_pass + head.n_fail)})",
        "",
        "## 总览",
        "",
        "| 指标 | base | head | Δ |",
        "|---|---:|---:|---:|",
        f"| pass@1 | {base.pass_rate:.1%} | {head.pass_rate:.1%} | {delta:+.1f} pp "
        f"(95% CI {ci_low:+.1f}–{ci_high:+.1f} pp) |",
        f"| 平均步数 | {base.avg_steps:.2f} | {head.avg_steps:.2f} | {head.avg_steps - base.avg_steps:+.2f} |",
        f"| 每任务 token | {base.tokens_per_task:,.0f} | {head.tokens_per_task:,.0f} | {head.tokens_per_task - base.tokens_per_task:+,.0f} |",
        f"| 每任务成本 | ${base.cost_per_task:.6f} | ${head.cost_per_task:.6f} | ${head.cost_per_task - base.cost_per_task:+.6f} |",
        f"| p95 延迟 | {base.p95_latency:.0f} ms | {head.p95_latency:.0f} ms | {head.p95_latency - base.p95_latency:+.0f} ms |",
        f"| 工具错误率 | {base.tool_error_rate:.1%} | {head.tool_error_rate:.1%} | {(head.tool_error_rate - base.tool_error_rate) * 100:+.1f} pp |",
        "",
        "## 分族变化",
        "",
        "| family | base | head | Δ |",
        "|---|---:|---:|---:|",
    ]
    for family, (b, bn, h, hn) in per_family.items():
        lines.append(f"| `{family}` | {b}/{bn} | {h}/{hn} | {h - b:+d} |")
    lines += ["", "## 归因变化", "", "| 类别 | base | head | Δ |", "|---|---:|---:|---:|"]
    for category in CATEGORIES:
        b = base_attr.get(category, 0)
        h = head_attr.get(category, 0)
        lines.append(f"| `{category}` | {b} | {h} | {h - b:+d} |")
    lines.append("")

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return path


def _pass_flags(store: Store, run_id: str) -> dict[str, int]:
    return {
        trace["case_id"]: 1 if trace["status"] == "pass" else 0
        for trace in store.traces_for_run(run_id)
        if trace["status"] in {"pass", "fail"}
    }


def print_summary(store: Store, dataset: Dataset, run_id: str) -> None:
    metrics = compute_metrics(store, run_id)
    attr = summarize_run(store, dataset, run_id)["counts"]
    print(f"run        {run_id}")
    print(f"agent      {metrics.agent_version}  model {metrics.model}")
    print(f"dataset    {metrics.dataset_version}  n={metrics.n}")
    print(f"pass@1     {metrics.pass_rate:.1%}  ({metrics.n_pass}/{metrics.n_pass + metrics.n_fail})")
    print(f"steps      {metrics.avg_steps:.2f}  tokens/task {metrics.tokens_per_task:,.0f}")
    print(f"cost       ${metrics.total_cost:.6f} total  ${metrics.cost_per_task:.6f}/task")
    print(f"latency    p50 {metrics.p50_latency:.0f}ms  p95 {metrics.p95_latency:.0f}ms")
    print(f"tools      error rate {metrics.tool_error_rate:.1%}")
    print("failures   " + ", ".join(f"{k}={v}" for k, v in sorted(attr.items())))

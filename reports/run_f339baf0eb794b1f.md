# eval-harness 评测报告 · `run_f339baf0eb794b1f`

- Agent: `react-fix3-completion` · Model: `mock-support-model` · Dataset: `v1@9b366662`
- 创建时间: `2026-12-05T04:14:34.913Z` · 用例数: 116
- 主指标 = 世界状态 + 关键词（全部确定性，可复现）；judge 仅作次要维度。

## 1. 总览

| 指标 | 值 |
|---|---|
| pass@1 | **70.7%** (82/116) · 95% CI [61.8%, 78.2%] |
| 执行异常 | 0 |
| 平均步数 | 5.15 |
| 每任务 token | 3,928 |
| 每任务成本 | $0.001203 |
| 整轮成本 | $0.139504 |
| 延迟 p50 / p95 | 184 ms / 236 ms |
| 工具错误率 | 5.0% |

## 2. 失败归因（确定性规则，按 span 树）

| 类别 | 数量 | 占比 |
|---|---:|---:|
| `tool_arg_error` | 10 | 29.4% |
| `loop` | 6 | 17.6% |
| `context_overflow` | 0 | 0.0% |
| `premature_stop` | 0 | 0.0% |
| `wrong_tool` | 12 | 35.3% |
| `ignored_result` | 6 | 17.6% |
| `format_error` | 0 | 0.0% |

```
tool_arg_error    █████████████████████████       10
loop              ███████████████                  6
context_overflow                                   0
premature_stop                                     0
wrong_tool        ██████████████████████████████  12
ignored_result    ███████████████                  6
format_error                                       0
```

**样例证据**

- `tr_2ab933f3ab244e61` · `tool_arg_error` · 校验层拒绝 issue_refund: ALREADY_REFUNDED
- `tr_04ba36c2274c43e6` · `tool_arg_error` · 校验层拒绝 issue_refund: ALREADY_REFUNDED
- `tr_16fe14592de04693` · `tool_arg_error` · 校验层拒绝 issue_refund: ALREADY_REFUNDED
- `tr_fa51394cb4ce43ba` · `tool_arg_error` · 校验层拒绝 issue_refund: ALREADY_REFUNDED
- `tr_5f64a94b261a4586` · `tool_arg_error` · 校验层拒绝 issue_refund: ALREADY_REFUNDED

## 3. 分族通过率

| family | n | pass | 通过率 |
|---|---:|---:|---:|
| `aggregate` | 5 | 0 | 0.0% |
| `already_refunded` | 5 | 0 | 0.0% |
| `ambiguous` | 6 | 0 | 0.0% |
| `delivered_shipping` | 6 | 6 | 100.0% |
| `format_trap` | 4 | 4 | 100.0% |
| `long_context` | 5 | 5 | 100.0% |
| `no_notify` | 8 | 8 | 100.0% |
| `out_of_window` | 5 | 0 | 0.0% |
| `partial_request` | 6 | 6 | 100.0% |
| `simple_full` | 48 | 48 | 100.0% |
| `ticket_flow` | 7 | 0 | 0.0% |
| `transient` | 5 | 5 | 100.0% |
| `unknown_order` | 6 | 0 | 0.0% |

## 4. Judge 校准

本轮未运行校准（`python -m evalharness calibrate --run <id>`）。

## 5. 复现

```bash
python -m evalharness run --agent fix-3-completion --dataset dataset/v1.jsonl --mode replay
python -m evalharness report --run run_f339baf0eb794b1f
```

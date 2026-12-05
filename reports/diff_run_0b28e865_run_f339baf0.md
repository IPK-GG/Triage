# Run diff · `react-fix2-control` → `react-fix3-completion`

- base: `run_0b28e8655aca4a78` (pass@1 60.3%)
- head: `run_f339baf0eb794b1f` (pass@1 70.7%)

## 总览

| 指标 | base | head | Δ |
|---|---:|---:|---:|
| pass@1 | 60.3% | 70.7% | +10.3 pp (95% CI +5.2–+15.5 pp) |
| 平均步数 | 4.72 | 5.15 | +0.43 |
| 每任务 token | 3,558 | 3,928 | +370 |
| 每任务成本 | $0.001088 | $0.001203 | $+0.000114 |
| p95 延迟 | 229 ms | 236 ms | +7 ms |
| 工具错误率 | 5.3% | 5.0% | -0.3 pp |

## 分族变化

| family | base | head | Δ |
|---|---:|---:|---:|
| `aggregate` | 0/5 | 0/5 | +0 |
| `already_refunded` | 0/5 | 0/5 | +0 |
| `ambiguous` | 0/6 | 0/6 | +0 |
| `delivered_shipping` | 6/6 | 6/6 | +0 |
| `format_trap` | 0/4 | 4/4 | +4 |
| `long_context` | 5/5 | 5/5 | +0 |
| `no_notify` | 0/8 | 8/8 | +8 |
| `out_of_window` | 0/5 | 0/5 | +0 |
| `partial_request` | 6/6 | 6/6 | +0 |
| `simple_full` | 48/48 | 48/48 | +0 |
| `ticket_flow` | 0/7 | 0/7 | +0 |
| `transient` | 5/5 | 5/5 | +0 |
| `unknown_order` | 0/6 | 0/6 | +0 |

## 归因变化

| 类别 | base | head | Δ |
|---|---:|---:|---:|
| `tool_arg_error` | 10 | 10 | +0 |
| `loop` | 6 | 6 | +0 |
| `context_overflow` | 0 | 0 | +0 |
| `premature_stop` | 8 | 0 | -8 |
| `wrong_tool` | 12 | 12 | +0 |
| `ignored_result` | 6 | 6 | +0 |
| `format_error` | 4 | 0 | -4 |

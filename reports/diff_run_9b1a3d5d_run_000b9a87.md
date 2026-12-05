# Run diff · `react-baseline` → `react-fix4-capability`

- base: `run_9b1a3d5d0ef04831` (pass@1 41.4%)
- head: `run_000b9a87c2934f31` (pass@1 94.8%)

## 总览

| 指标 | base | head | Δ |
|---|---:|---:|---:|
| pass@1 | 41.4% | 94.8% | +53.4 pp (95% CI +44.8–+62.9 pp) |
| 平均步数 | 4.48 | 5.42 | +0.94 |
| 每任务 token | 3,715 | 4,142 | +427 |
| 每任务成本 | $0.001121 | $0.001271 | $+0.000150 |
| p95 延迟 | 120 ms | 190 ms | +70 ms |
| 工具错误率 | 5.7% | 4.8% | -0.8 pp |

## 分族变化

| family | base | head | Δ |
|---|---:|---:|---:|
| `aggregate` | 0/5 | 5/5 | +5 |
| `already_refunded` | 0/5 | 5/5 | +5 |
| `ambiguous` | 0/6 | 0/6 | +0 |
| `delivered_shipping` | 0/6 | 6/6 | +6 |
| `format_trap` | 0/4 | 4/4 | +4 |
| `long_context` | 0/5 | 5/5 | +5 |
| `no_notify` | 0/8 | 8/8 | +8 |
| `out_of_window` | 0/5 | 5/5 | +5 |
| `partial_request` | 0/6 | 6/6 | +6 |
| `simple_full` | 48/48 | 48/48 | +0 |
| `ticket_flow` | 0/7 | 7/7 | +7 |
| `transient` | 0/5 | 5/5 | +5 |
| `unknown_order` | 0/6 | 6/6 | +6 |

## 归因变化

| 类别 | base | head | Δ |
|---|---:|---:|---:|
| `tool_arg_error` | 17 | 0 | -17 |
| `loop` | 6 | 0 | -6 |
| `context_overflow` | 5 | 0 | -5 |
| `premature_stop` | 13 | 0 | -13 |
| `wrong_tool` | 12 | 0 | -12 |
| `ignored_result` | 11 | 6 | -5 |
| `format_error` | 4 | 0 | -4 |

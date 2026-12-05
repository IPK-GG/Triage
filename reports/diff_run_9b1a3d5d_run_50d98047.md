# Run diff · `react-baseline` → `react-fix1-validation`

- base: `run_9b1a3d5d0ef04831` (pass@1 41.4%)
- head: `run_50d98047ee264de0` (pass@1 51.7%)

## 总览

| 指标 | base | head | Δ |
|---|---:|---:|---:|
| pass@1 | 41.4% | 51.7% | +10.3 pp (95% CI +5.2–+16.4 pp) |
| 平均步数 | 4.48 | 4.54 | +0.06 |
| 每任务 token | 3,715 | 3,789 | +74 |
| 每任务成本 | $0.001121 | $0.001143 | $+0.000022 |
| p95 延迟 | 120 ms | 208 ms | +88 ms |
| 工具错误率 | 5.7% | 5.9% | +0.2 pp |

## 分族变化

| family | base | head | Δ |
|---|---:|---:|---:|
| `aggregate` | 0/5 | 0/5 | +0 |
| `already_refunded` | 0/5 | 0/5 | +0 |
| `ambiguous` | 0/6 | 0/6 | +0 |
| `delivered_shipping` | 0/6 | 6/6 | +6 |
| `format_trap` | 0/4 | 0/4 | +0 |
| `long_context` | 0/5 | 0/5 | +0 |
| `no_notify` | 0/8 | 0/8 | +0 |
| `out_of_window` | 0/5 | 0/5 | +0 |
| `partial_request` | 0/6 | 6/6 | +6 |
| `simple_full` | 48/48 | 48/48 | +0 |
| `ticket_flow` | 0/7 | 0/7 | +0 |
| `transient` | 0/5 | 0/5 | +0 |
| `unknown_order` | 0/6 | 0/6 | +0 |

## 归因变化

| 类别 | base | head | Δ |
|---|---:|---:|---:|
| `tool_arg_error` | 17 | 10 | -7 |
| `loop` | 6 | 6 | +0 |
| `context_overflow` | 5 | 5 | +0 |
| `premature_stop` | 13 | 13 | +0 |
| `wrong_tool` | 12 | 12 | +0 |
| `ignored_result` | 11 | 6 | -5 |
| `format_error` | 4 | 4 | +0 |

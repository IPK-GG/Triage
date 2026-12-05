# Run diff · `react-fix3-completion` → `react-fix4-capability`

- base: `run_f339baf0eb794b1f` (pass@1 70.7%)
- head: `run_000b9a87c2934f31` (pass@1 94.8%)

## 总览

| 指标 | base | head | Δ |
|---|---:|---:|---:|
| pass@1 | 70.7% | 94.8% | +24.1 pp (95% CI +17.2–+31.9 pp) |
| 平均步数 | 5.15 | 5.42 | +0.28 |
| 每任务 token | 3,928 | 4,142 | +214 |
| 每任务成本 | $0.001203 | $0.001271 | $+0.000069 |
| p95 延迟 | 236 ms | 190 ms | -46 ms |
| 工具错误率 | 5.0% | 4.8% | -0.2 pp |

## 分族变化

| family | base | head | Δ |
|---|---:|---:|---:|
| `aggregate` | 0/5 | 5/5 | +5 |
| `already_refunded` | 0/5 | 5/5 | +5 |
| `ambiguous` | 0/6 | 0/6 | +0 |
| `delivered_shipping` | 6/6 | 6/6 | +0 |
| `format_trap` | 4/4 | 4/4 | +0 |
| `long_context` | 5/5 | 5/5 | +0 |
| `no_notify` | 8/8 | 8/8 | +0 |
| `out_of_window` | 0/5 | 5/5 | +5 |
| `partial_request` | 6/6 | 6/6 | +0 |
| `simple_full` | 48/48 | 48/48 | +0 |
| `ticket_flow` | 0/7 | 7/7 | +7 |
| `transient` | 5/5 | 5/5 | +0 |
| `unknown_order` | 0/6 | 6/6 | +6 |

## 归因变化

| 类别 | base | head | Δ |
|---|---:|---:|---:|
| `tool_arg_error` | 10 | 0 | -10 |
| `loop` | 6 | 0 | -6 |
| `context_overflow` | 0 | 0 | +0 |
| `premature_stop` | 0 | 0 | +0 |
| `wrong_tool` | 12 | 0 | -12 |
| `ignored_result` | 6 | 6 | +0 |
| `format_error` | 0 | 0 | +0 |

# Run diff · `react-fix1-validation` → `react-fix2-control`

- base: `run_50d98047ee264de0` (pass@1 51.7%)
- head: `run_0b28e8655aca4a78` (pass@1 60.3%)

## 总览

| 指标 | base | head | Δ |
|---|---:|---:|---:|
| pass@1 | 51.7% | 60.3% | +8.6 pp |
| 平均步数 | 4.54 | 4.72 | +0.17 |
| 每任务 token | 3,789 | 3,558 | -231 |
| 每任务成本 | $0.001143 | $0.001088 | $-0.000055 |
| p95 延迟 | 208 ms | 229 ms | +21 ms |
| 工具错误率 | 5.9% | 5.3% | -0.6 pp |

## 分族变化

| family | base | head | Δ |
|---|---:|---:|---:|
| `aggregate` | 0/5 | 0/5 | +0 |
| `already_refunded` | 0/5 | 0/5 | +0 |
| `ambiguous` | 0/6 | 0/6 | +0 |
| `delivered_shipping` | 6/6 | 6/6 | +0 |
| `format_trap` | 0/4 | 0/4 | +0 |
| `long_context` | 0/5 | 5/5 | +5 |
| `no_notify` | 0/8 | 0/8 | +0 |
| `out_of_window` | 0/5 | 0/5 | +0 |
| `partial_request` | 6/6 | 6/6 | +0 |
| `simple_full` | 48/48 | 48/48 | +0 |
| `ticket_flow` | 0/7 | 0/7 | +0 |
| `transient` | 0/5 | 5/5 | +5 |
| `unknown_order` | 0/6 | 0/6 | +0 |

## 归因变化

| 类别 | base | head | Δ |
|---|---:|---:|---:|
| `tool_arg_error` | 10 | 10 | +0 |
| `loop` | 6 | 6 | +0 |
| `context_overflow` | 5 | 0 | -5 |
| `premature_stop` | 13 | 8 | -5 |
| `wrong_tool` | 12 | 12 | +0 |
| `ignored_result` | 6 | 6 | +0 |
| `format_error` | 4 | 4 | +0 |

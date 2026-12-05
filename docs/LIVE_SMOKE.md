# 真实模型 smoke（DeepSeek）

> 目的：验证“换 backend 就能跑真实模型”，并观察同一套 scaffold 在真实模型上的行为差异。
> **这不是主实验**：样本只有 20 条，主结论仍以 116 条 mock + cassette 的可复现实验为准。

## 1. 设置

| 项 | 值 |
|---|---|
| 日期 | 2026-12-05 |
| Provider | DeepSeek（OpenAI-compatible） |
| 模型 | `deepseek-chat`（响应头返回 `deepseek-flash`） |
| 样本 | `dataset/v1.jsonl[::6][:20]`，跨 family 分层 |
| 温度 | 0 |
| 并发 | 1 |
| cassette | `data/live_cassettes/`（本地，不入库） |

## 2. 结果

| 组合 | pass@1 | 95% CI | 成本 |
|---|---:|---|---:|
| mock baseline | 8/20（40%） | — | $0 |
| mock fix-3 | 14/20（70%） | — | $0 |
| **DeepSeek baseline** | **16/20（80%）** | 58.4%–91.9% | $0.0449 |
| **DeepSeek fix-3** | **19/20（95%）** | 76.3%–99.3% | $0.0430 |

- 20 条 live 合计约 **$0.088（¥0.63）**；加上一次 8 条预跑，总计约 **$0.11（¥0.8）**。
- 响应 usage 来自 provider（不是估算），成本按 DeepSeek 公开价计算。

## 3. 失败样本（DeepSeek baseline）

| case | family | 归因 | 证据 |
|---|---|---|---|
| `t_049` | delivered_shipping | `tool_arg_error` | 退 219，应退 179（把 20 运费也退了） |
| `t_073` | unknown_order | `wrong_tool` | 用 `query_sql/search_customer` 代替 `get_order`，没发客户邮件 |
| `t_097` | no_notify | `tool_arg_error` | 退 269，应退 259 |
| `t_103` | aggregate | `tool_arg_error` | 生成的 SQL 被只读工具拒绝（INVALID_SQL） |

修复版只失败 `t_073`（订单不存在场景），其余三类被校验层/完成度检查拦住。

## 4. 结论

1. **adapter 可用**：同一套 `ReActAgent`、工具与世界状态评分，换 backend 后无需改评测协议。
2. **guard 对真实模型同样有效**：baseline 80% → fix-3 95%，与 mock 上 40% → 70% 的方向一致。
3. **真实模型会“好心多退运费”**：需要政策 prompt 或校验层，不能只靠模型自觉。
4. **工具/纪律要适配**：真实模型会写复杂 SQL、选错工具；只读 SQL 工具的语法边界要设计得更清晰。
5. **κ 不能跨模型复用**：现有 κ 只对 mock 有意义；真实模型要重新标注/校准。

## 5. 复现

```bash
python scripts/provider_smoke.py --dry-run
DEEPSEEK_API_KEY=... python scripts/provider_smoke.py --limit 20 --stride 6 --mode auto
DEEPSEEK_API_KEY=... python scripts/provider_smoke.py --limit 20 --stride 6 --agent fix-3-completion --mode auto
```

> 费用会随样本数线性增长；116 条全量约 $0.25–0.30。

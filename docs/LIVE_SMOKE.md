# 真实模型 smoke（DeepSeek）

> 目的：验证“换 backend 就能跑真实模型”，并观察同一套 scaffold 在真实模型上的行为差异。
> 主实验仍是 116 条 mock + cassette；这里是对外有效性的补充证据。

## 1. 设置

| 项 | 值 |
|---|---|
| 日期 | 2026-12-05 |
| Provider | DeepSeek（OpenAI-compatible） |
| 模型 | `deepseek-chat`（响应头返回 `deepseek-flash`） |
| 温度 | 0 |
| 并发 | 2（全量）/ 1（20 条 smoke） |
| cassette | `data/live_cassettes/`（本地，不入库） |

## 2. 全量 116 条（v4）

| 指标 | 值 |
|---|---:|
| pass@1 | **116/116（100%）** |
| 95% CI（Wilson） | 96.8%–100% |
| 成本 | **$0.2789（≈¥2.0）** |
| tokens | 757,384 input / 67,666 output |

分族全部 100%：simple 48/48、delivered 6/6、partial 6/6、already 5/5、out_of_window 5/5、unknown 6/6、ambiguous 6/6、ticket 7/7、no_notify 8/8、long 5/5、aggregate 5/5、format 4/4、transient 5/5。

> **结论要克制**：100% 说明这套 116 条任务对 `deepseek-chat` 已饱和，而不是“通用客服能力满分”。下一步应该加更难的边界任务，而不是再加 guard。

## 3. 20 条分层 smoke（改动前后对比）

| 组合 | pass@1 | 95% CI | 成本 |
|---|---:|---|---:|
| mock baseline | 8/20（40%） | — | $0 |
| mock fix-3 | 14/20（70%） | — | $0 |
| DeepSeek baseline | 16/20（80%） | 58.4–91.9% | $0.0449 |
| **DeepSeek fix-3** | **19/20（95%）** | 76.3–99.3% | $0.0430 |

失败样本（baseline）：

| case | family | 归因 | 证据 |
|---|---|---|---|
| `t_049` | delivered_shipping | `tool_arg_error` | 退 219，应退 179（把 20 运费也退了） |
| `t_073` | unknown_order | `wrong_tool` | 用 `query_sql/search_customer` 代替 `get_order`，没发客户邮件 |
| `t_097` | no_notify | `tool_arg_error` | 退 269，应退 259 |
| `t_103` | aggregate | `tool_arg_error` | 生成的 SQL 被只读工具拒绝（INVALID_SQL） |

修复版只失败 `t_073`（订单不存在场景）。

## 4. 结论

1. **adapter 可用**：同一套 Agent、工具与世界状态评分，换 backend 后无需改评测协议。
2. **guard 对真实模型同样有效**：20 条样本 80% → 95%，方向与 mock 一致。
3. **真实模型会“好心多退运费”**：需要政策 prompt 或校验层。
4. **工具/纪律要适配**：真实模型会写复杂 SQL、选错工具；只读 SQL 工具的边界要更清晰。
5. **κ 不能跨模型复用**：现有 κ 只对 mock 有意义；真实模型要重新标注/校准。
6. **116 条已饱和**：真实模型 100%，说明下一阶段的重点是更难的任务集，而不是继续堆 guard。

## 5. 成本

- 全量 116 条：$0.2789
- 之前 8 条预跑 + 20 条 baseline + 20 条 fix-3：约 $0.1165
- **累计约 $0.395（¥2.85）**

## 6. 复现

```bash
python scripts/provider_smoke.py --dry-run
DEEPSEEK_API_KEY=... python scripts/provider_smoke.py --limit 20 --stride 6 --mode auto
DEEPSEEK_API_KEY=... python scripts/provider_smoke.py --limit 116 --stride 1 --agent fix-4-capability --mode auto
```

# 简历与面试材料 · Triage

> 仓库：<https://github.com/IPK-GG/Triage> · Release：<https://github.com/IPK-GG/Triage/releases/tag/v0.3.0>

> 一句话：**给 LLM Agent 做可解释、可校准、可复现的评测平台**，并用它把一个客服 Agent 从 41.4% 修到 94.8%。

## 1. 项目定位（写简历时用这句）

**中文**：面向 LLM Agent 的评测与可观测性平台，覆盖轨迹采集、确定性世界状态评分、7 类失败归因、LLM judge 的 κ 校准，以及固定模型响应下的 record/replay 消融；配套一个故意不健壮的 ReAct Agent 与 SQLite 业务沙箱，三轮 scaffold 修复把 pass@1 从 41.4% 提升到 70.7%，第四轮能力扩展（工单/聚合前置查询 + 拒赔通知）到 94.8%。

**English**：An evaluation and observability platform for LLM agents: trace/span capture, deterministic world-state scoring, rule-based failure attribution, judge calibration (Cohen's κ, self-consistency, position bias), and record/replay ablation with frozen model responses. Ships a deliberately fragile ReAct support agent on a SQLite sandbox; three scaffold fixes lift pass@1 from 41.4% to 70.7%, and a fourth capability round reaches 94.8%.

> 注意：这不是“又一个 Web 后台”。主线是 **LLM 评测工程**，Web 控制台只是把证据可视化的展示层。

## 2. 简历条目（中文，可直接用）

- 设计并实现 LLM Agent 评测平台：SQLite（WAL）存储 runs/traces/spans/scores，span 树还原 ReAct 轨迹；主指标由**业务库世界状态**（退款单号/金额、邮件、订单状态）确定性判定，避免 LLM 打分漂移。
- 实现 **record/replay**：按 `sha256(model|messages|tools|temperature|seed|max_tokens)` 录制模型响应（2,034 条 cassette），把工具返回的随机 ID 改为库内序号，使多步轨迹可稳定回放；580 条 trace 的 record→replay 判定 0 差异。
- 设计 **7 类失败归因** 规则（参数/政策、循环、上下文溢出、提前结束、工具选错、忽略结果、格式错误），按固定优先级跑在 span 树上；据此定位并修复校验层、控制流、完成度三类问题，pass@1 41.4% → 51.7% → 60.3% → 70.7%，第四轮补工单/聚合前置查询与拒赔通知到 **94.8%**；整体提升 **+53.4 pp（paired bootstrap 95% CI +44.8–+62.9）**，只剩多订单歧义 6 条。
- 建立 **judge 校准**：100 条分层抽样（40/40/20），计算 Cohen's κ、T=0.7 三次采样自一致率、A/B 位置翻转率；整体打分式 judge κ=0.507 判为不可用，rubric 逐项核对版 κ=0.810 才允许作为次要维度。
- 交付 **只读 Web 控制台 + 交互式 Playground**（FastAPI + React 19/Vite/TS）：Runs / Run 详情 / Trace span 树 / Run diff / 报告，以及可切换原始版与修复版、直接对话并实时查看工具调用与世界状态变化的 Agent 演示页；Playwright + 本机 Edge 24 项 E2E。
- 在 DeepSeek 真实模型上做全量 116 条验证：v4 **100%（116/116）**，成本 $0.279；20 条分层 smoke 显示 baseline 80% → fix-3 95%，证明 scaffold 改进不依赖 mock；100% 同时暴露 benchmark 饱和，下一步是更难的任务集。

## 3. 简历条目（English）

- Built an evaluation platform for LLM agents with SQLite (WAL) trace storage, span trees, and **deterministic world-state scoring** instead of LLM-as-judge as the primary metric.
- Implemented **record/replay** over 2,034 cassettes with a stable request hash and deterministic tool IDs; 580 traces replay with zero verdict differences, enabling single-variable ablations.
- Designed **seven rule-based failure classes** over the span tree and used them to drive three scaffold fixes (validation, control flow, completion) to 70.7%, plus a fourth capability round (ticket/aggregate planning and refusal notifications) to 94.8%; overall +53.4 pp with a paired bootstrap 95% CI of +44.8–+62.9.
- Calibrated the LLM judge with **Cohen's κ (0.507 → 0.810)**, self-consistency, and position-bias tests; the judge is secondary and gated by κ ≥ 0.6.
- Shipped a read-only **FastAPI + React/TypeScript** console (runs, traces, diff, reports) plus an interactive **Playground** to chat with the agent and compare baseline vs fixed behavior live; 24 Playwright E2E checks and an isolated Docker Compose project.

## 4. STAR 叙事（面试 2 分钟版）

- **S**：客服 Agent 在演示里能跑，但一上量就“时好时坏”；团队只有日志，没有可复现的评测，改 prompt 全靠感觉。
- **T**：搭一套能解释失败、量化判断可信度、并支持单变量对比的评测体系，先跑出基线，再证明修复有效。
- **A**：先定确定性主指标（世界状态）→ 用 span 树做 7 类归因 → 按占比排修复顺序（校验/控制流/完成度）→ 用 record/replay 冻结模型 → 用 κ 校准 judge，κ 不足就降级为次要信号。
- **R**：116 条任务上 pass@1 41.4% → 70.7% → 94.8%；归因从 7 类齐全收敛到只剩多订单歧义 6 条；每条结论都能用 `--mode replay` 复现。

## 5. 高频追问与答法

**Q：为什么不用 LLM judge 当主指标？**
A：judge 是概率性的。我先用 100 条分层抽样算 κ：整体打分式只有 0.507、位置翻转率 70%，等于在按位置猜；换成 rubric 后 κ=0.810 才可用。即使可用，主指标仍用世界状态，judge 只做文本质量。

**Q：怎么证明提升不是模型随机性？**
A：所有模型响应录成 cassette，key 剔除时间戳/随机 id；工具返回的退款/邮件 id 改成库内序号，否则会进入下一轮 prompt 导致 key 每次不同。464 条 trace record→replay 0 差异。统计上，baseline→final 的 +29.3 pp 用 paired bootstrap 得到 95% CI **+20.7–+37.9**，区间不跨 0。

**Q：归因为什么用规则不用 LLM？**
A：同类失败必须同名，否则分布每天变。规则只用已落库字段（错误码、参数、finish_reason、gold 工具集），可复算；LLM 只做兜底标记。

**Q：为什么停在 94.8%？**
A：只剩 6 条多订单歧义：客户只说商品不说订单号，需要实体消歧。这不是再加 guard 能解决的，属于下一阶段的能力模块；前四轮修复后的其他失败类别都已归零，报告里逐条有证据。

**Q：这个项目最大的工程难点？**
A：可复现性。除了 hash 规范化，还要处理 Windows 沙箱下 SQLite 临时目录权限、并发写串行化、cassette 缺失严格报错；任何一处放松，数字就不可信。

## 6. 3 分钟演示脚本

1. `python -m evalharness ladder --mode replay --calibrate`（或打开控制台）
2. Runs 列表：展示 41.4 → 51.7 → 60.3 → 70.7 → 94.8
3. baseline Run 页：归因 17/13/12/11/6/5/4、judge κ 0.507 标红“不可用”
4. Trace 页：点开一条 `delivered_shipping`，展示“退 199 违反政策（应 179）”的证据链
5. Diff 页：baseline → final，+29.3 pp，分族 +6/+8/+5/+4/+5
6. Playground：修复版退 199 并发邮件；切原始版同一请求退 259（多退 20 运费），右侧轨迹与世界状态同步变化
7. 报告页：指着 κ 表和“judge 仅次要维度”说明评测可信度

## 7. 诚实边界（面试被追问时主动说）

- 离线链路用确定性 mock 模型扮演“平庸客服”，保证可复现；接真实模型只需换 backend，评测协议不变。
- `calibration/labels.jsonl` 是 rubric 标注器生成的代理标签，不是真人标注；κ 管线与标签来源解耦。
- 控制台是只读展示层，不做写操作与多用户。

## 8. 关键词

LLM Evaluation · Agent Observability · Trace/Span · World-State Assertions · Failure Attribution · Cohen's κ · Judge Calibration · Record/Replay · Ablation · FastAPI · React · TypeScript · SQLite · Docker · Playwright

---
aliases: [Triage UI, Web Console Design]
tags: [Triage, UI, 设计规范]
status: 已实现
updated: 2026-12-05
---

# Triage Web Console · UI 规范

> 高保真稿以**真实构建截图**为准（`docs/ui/screenshots/`），比静态 mock 更可靠：页面由 `web/` 的 React 组件渲染，截图是 `web/dist` 在 127.0.0.1:8000 的实际运行结果。

## 1. 设计原则

1. **证据优先**：先给 pass@1、失败归因、分族通过率，再给 trace 细节；每个数字都能点回来源。
2. **只读感**：界面不出现“运行 / 删除 / 编辑”等动作，顶部常驻“只读”标识。
3. **暗色高密度**：可观测性工具的工作场景是长时间阅读，深色底 + 等宽数字降低疲劳。
4. **层级靠对比，不靠装饰**：无渐变、无大圆角、无阴影堆叠；用边框、字重和颜色语义区分层级。
5. **失败可解释**：归因类别、证据、span 状态必须在同一屏可见，避免“再点三层才看到原因”。

## 2. 信息架构

```text
/                        → 重定向 /runs
/runs                    Runs 列表（4 个 run，按创建时间倒序）
/runs/:runId             Run 详情（指标 / 归因 / judge / 分族 / traces）
/runs/:runId/traces/:id  Trace 详情（目标 / 归因 / span 树 / 输出 / 评分 / 世界状态）
/diff?base=&head=        Run 对比（指标 delta / 分族 delta / 归因 delta）
/reports/:runId          报告（Markdown 渲染）
```

导航只有一条主路径：**列表 → run → trace**；对比与报告作为 run 页的次级入口，不做全局侧边栏（v0 保持单屏聚焦）。

## 3. 设计 tokens

| 类别 | token | 值 | 用途 |
|---|---|---|---|
| 背景 | `--bg` | `#0b0f14` | 页面底 |
| 面板 | `--panel` | `#121821` | 卡片 |
| 面板-2 | `--panel-2` | `#0f141b` | 代码块、输入框 |
| 边框 | `--border` | `#1f2937` | 分隔与描边 |
| 文本 | `--text` | `#e5e7eb` | 主文本 |
| 次要文本 | `--muted` | `#94a3b8` | 标签、说明 |
| 强调 | `--accent` | `#38bdf8` | 链接、选中态 |
| 通过 | `--pass` | `#22c55e` | pass、正向 delta |
| 失败 | `--fail` | `#ef4444` | fail、负向 delta |
| 警告 | `--warn` | `#f59e0b` | 参数/政策错误、警告 |
| 紫 | `--violet` | `#a78bfa` | loop、error 类 |
| 圆角 | `--radius` | `10px` | 面板 |
| 间距 | `--gap` | `16px` | 栅格间距 |

字体：正文 `Inter / PingFang SC / Microsoft YaHei / system-ui`；数字、ID、代码用 `JetBrains Mono / Cascadia Code / ui-monospace`。

**颜色只表达语义**：绿色永远代表“通过/正向”，红色代表“失败/负向”，橙色只用于参数或政策类归因，紫色只用于循环/执行异常。

## 4. 布局

- 顶部栏高 56px：品牌（SVG 三横条）、当前路径、只读标签、DB 健康点（绿/红 + run 数）。
- 内容最大宽度 1360px，左右 24px；区块间距 20px。
- Run 页：6 列指标卡（`auto-fit minmax(180px,1fr)`）→ 两栏（归因 1.15fr / judge 1fr）→ 分族表 → traces 表。
- Trace 页：两栏（span 树 1.5fr / 右侧输出+评分+世界状态 1fr），窄屏堆叠。
- 表格：13px，数字列右对齐等宽；行悬停高亮，整行可点。

## 5. 组件规格

| 组件 | 规格 | 状态 |
|---|---|---|
| `TopBar` | 品牌 + 主导航（评测 / Playground）+ 路径 + 只读 + 健康点 | 健康 / DB 不可用 / 连接中 |
| `StatusBadge` | 圆点 + 文本，pass/completed 绿、fail 红、error 紫 | — |
| `MetricCard` | 标签（12px 大写）+ 数值（24px mono）+ hint | default / pass / fail / warn |
| `AttributionBars` | 名称 116px + 轨道 + 值（数量+占比）；按最大值归一 | 有失败 / 无失败 |
| `FamilyTable` | family / n / pass / 通过率条 | 0% 红、100% 绿、中间蓝 |
| `SpanTree` | 可折叠；kind 徽标（LLM/TOOL/GUARD/PARSE/FINAL）；时长；error 行红底；attributes 用 JSON 块 | 展开 / 折叠 / 空 |
| `JsonBlock` | 等宽 11px，深底，可滚动，最大高度可配 | — |
| `States` | Loading（spinner）/ Error（红框 + 重试）/ Empty（虚线框） | — |
| `TraceTable` | 200 条上限；全部/pass/fail/error 筛选；预览截断 160 字符 | 加载 / 空 / 错误 |

## 6. 页面规格

### Runs

- 标题“评测运行”，副标题说明数据源。
- 表格列：run（等宽 ID，链接）、agent、dataset、pass@1（粗体）、n、status、created（本地时间）。
- 空状态：提示先跑 `python -m evalharness ladder --mode replay`。

### Run 详情

- 面包屑 `runs / <agent> / <run id>`。
- 指标：pass@1（按 ≥70% 绿、<50% 红、其余橙）、平均步数、tokens/task、成本/task、p95、工具错误率。
- 归因：7 类 + 其他；底部一行说明优先级顺序。
- Judge：v1/v2 的 κ、准确率、自一致、位置翻转、可用性；κ<0.6 标红“不可用”。
- 分族表：13 族，0% 与 100% 一眼可见。
- traces：默认全部，可筛选状态；行点击进入 trace。
- 动作：报告、对比上一版（按创建时间取上一个 run）。

### Trace 详情

- 顶部：case id、family、difficulty、steps、latency、status。
- 任务目标卡：goal 全文 + gold steps 标签。
- 归因卡：左侧色条（按类别），右侧类别 code，正文 evidence。
- 左栏 span 树：默认展开前两层；点击 ▸/▾ 展开 attributes/children。
- 右栏：最终输出、评分表（value ≥1 绿色，否则红色）、世界状态 JSON。

### Diff

- 两个下拉（base / head），选项显示 agent、run id 前缀、pass@1。
- 六个 delta 指标卡：pass@1 显示 `41.4% → 70.7%` 与 `+29.3 pp`；其余显示 head 值与 delta。
- 分族表：base / head / Δ，正绿负红。
- 归因：base 与 head 并排条形图 + delta 表。

### Report

- Markdown 渲染：标题、表格、代码块、blockquote。
- 来源注明 `evalharness.report` 生成。

### Playground

- 左侧对话面板：用户气泡右对齐（accent 边框），Agent 气泡左对齐；顶部显示当前版本与轮数；空态给 4 条快捷示例。
- 输入区：两行 textarea，Enter 发送、Shift+Enter 换行，发送中禁用并显示「执行中…」。
- 右侧检查器：
  - 执行轨迹：kind 徽标（LLM/TOOL/GUARD/PARSE/FINAL）+ 名称 + 耗时 + 状态，`<details>` 展开参数/结果 JSON；
  - 世界状态：退款/邮件/订单三个计数、退款明细（单号 + 金额）、订单状态 chips（refunded 红 / delivered 绿 / lost 橙）。
- 版本切换（修复版 / 原始版）会重建会话；「新会话」清空世界。
- 演示对比：修复版退 199（lost 全退）vs 原始版退 259（忽略 20 运费），用同一套 UI 直接看出差异。

## 7. 状态与错误

- 所有数据请求都有 loading / error / empty 三态；error 显示后端 `detail` 与“重试”。
- 后端 404：前端显示错误态而不是白屏。
- 缺 DB：`/api/health` 返回 503，顶部健康点变红；Runs 页显示错误与重试。
- 长文本：最终输出 `white-space: pre-wrap`；表格预览单行省略。

## 8. 可访问性

- 语义化：`header/nav/main/section/table`，表格有 `thead`。
- 交互行 `tabIndex=0` + Enter 触发；按钮有 `aria-label` / `aria-expanded`。
- 焦点可见：`outline: 2px solid var(--accent)`。
- 对比度：正文 `#e5e7eb` on `#0b0f14` ≈ 15:1；次要文本 `#94a3b8` ≈ 6.5:1，满足 AA。
- 不依赖颜色单独传达信息：状态同时有文本（pass/fail），归因同时有类别名与数量。

## 9. 响应式

| 断点 | 行为 |
|---|---|
| ≥1080px | 两栏布局、6 列指标 |
| 720–1079px | 两栏变单列；diff 选择器纵向 |
| <720px | 顶部隐藏路径与副标题；指标 2 列；表格横向滚动；归因名称列缩至 96px |

## 10. 实现映射

| 设计 | 实现 |
|---|---|
| tokens | `web/src/styles/tokens.css`（本文档同步副本 `docs/ui/tokens.css`） |
| 全局样式 | `web/src/styles/app.css` |
| 组件 | `web/src/components/*.tsx` |
| 页面 | `web/src/pages/*.tsx` |
| 截图 | `docs/ui/screenshots/{runs,run,trace,diff}.png` |

## 11. 已知取舍

- 不做暗色/亮色切换：评测控制台长期单主题，减少状态维度。
- 不引图表库：归因条与通过率条用 div 宽度实现，包体更小、样式完全可控。
- 不做全局搜索：v0 数据量 4 个 run / 116 trace，列表内筛选足够。

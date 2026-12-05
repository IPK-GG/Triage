# Triage Web Console — 接口与页面契约 v1

> 所有 Agent 开发前必读。任何实现与本文冲突时，以本文为准；需要变更先改本文。
> 代码事实来源：`Z:\Project\Triage`。评测链路（evalharness / dataset / cassettes）已冻结，控制台只读。

## 0. 目标与非目标

**目标**：把已有的 `data/eval.db` 变成可浏览的本地 Web 控制台——runs、run 详情、失败归因、分族通过率、trace 与 span 树、run diff、judge 校准、报告。

**非目标**：不写数据库、不触发评测、不改 evalharness 的评分/归因逻辑、不做登录、不做多租户、不做线上部署。

## 1. 目录归属（严格，不要越界）

| 目录 | 负责人 | 允许内容 |
|---|---|---|
| `docs/ui/**` | UI Agent | 设计规范、tokens.css、静态 HTML/CSS 高保真稿 |
| `web/**` | 前端 Agent | Vite + React + TS 源码、`package.json`、`web/.npmrc` |
| `server/**` | 后端 Agent | FastAPI 应用、`requirements.txt`、`server/README.md` |
| `qa/**` | 审核/检验 Agent | 测试、审查报告、验收脚本 |

禁止修改：根目录 `evalharness/`、`sandbox/`、`agent/`、`dataset/`、`cassettes/`、`reports/`、`README.md`、`pyproject.toml`。

## 2. 技术栈与运行

- 后端：Python 3.14 + FastAPI 0.162 + uvicorn（已装），复用 `evalharness` 模块，只读打开 `data/eval.db`。
- 前端：React 19 + TypeScript + Vite 7，路由用 `react-router-dom`，图表手写 SVG，不引 UI 框架。
- 依赖安装：`npm install --ignore-scripts`（`web/.npmrc` 已配置 workspace 内缓存）。
- **沙箱限制**：Vite build / dev 会 `spawn EPERM`。前端只允许 `node node_modules/typescript/bin/tsc --noEmit` 做类型检查；`npm run build` 由 lead 在集成时用授权执行。禁止为此改构建方案。
- 端口：后端 `8000`，前端 dev `5173`（代理 `/api` → 8000）。生产由 FastAPI 托管 `web/dist`。

## 3. 设计 tokens（前端直接使用，UI Agent 可扩展但不得改语义）

```css
--bg: #0b0f14;        --panel: #121821;      --panel-2: #0f141b;
--border: #1f2937;    --text: #e5e7eb;       --muted: #94a3b8;
--accent: #38bdf8;    --pass: #22c55e;       --fail: #ef4444;
--warn: #f59e0b;      --violet: #a78bfa;
--radius: 10px;       --gap: 16px;
--font: "Inter", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
--mono: "JetBrains Mono", "Cascadia Code", ui-monospace, monospace;
```

风格：深色可观测性控制台；数字用 mono；信息密度高但不拥挤；禁用大圆角与渐变装饰。

## 4. 页面与路由

| 路由 | 页面 | 核心内容 |
|---|---|---|
| `/` → `/runs` | 重定向 | — |
| `/runs` | Runs 列表 | run 表、agent/日期/通过率/状态、点击进详情 |
| `/runs/:runId` | Run 详情 | 指标卡、失败归因条形图、分族表、judge 校准卡 |
| `/runs/:runId/traces/:traceId` | Trace 详情 | 任务目标、span 树（可折叠）、最终输出、评分、世界状态、归因证据 |
| `/diff?base=&head=` | Run diff | 两个 run 选择器、指标 delta、分族 delta、归因 delta |
| `/reports/:runId` | 报告 | Markdown 渲染（可用 `marked`） |

全局：顶部栏（产品名 Triage、当前 run 面包屑、DB 状态点）、左侧不设导航（v0 从列表进入）。

## 5. API 契约

Base：`/api`。所有时间为 ISO8601 字符串。金额单位 USD，token 为整数。错误统一 `{"detail": "..."}`。

### 5.1 `GET /api/health`

```json
{"status":"ok","db":"data/eval.db","runs":4}
```

### 5.2 `GET /api/runs?limit=50`

```json
{"runs":[{
  "id":"run_9b1a3d5d0ef04831",
  "created_at":"2026-12-05T04:26:31.120Z",
  "agent_version":"react-baseline",
  "agent_key":"baseline",
  "dataset_version":"v1@9b366662",
  "model":"mock-support-model",
  "status":"completed",
  "n_traces":116,"n_pass":48,"pass_rate":0.414,
  "config_hash":"…","git_sha":null
}]}
```

### 5.3 `GET /api/runs/{run_id}`

```json
{
  "run": { "…同 5.2 的单条…" },
  "metrics": {
    "n":116,"n_pass":48,"n_fail":68,"n_error":0,"pass_rate":0.414,
    "pass_rate_ci":[0.329,0.504],
    "avg_steps":4.48,"tokens_per_task":3715,"cost_per_task":0.001121,
    "total_cost":0.130035,"p50_latency_ms":85,"p95_latency_ms":120,
    "tool_error_rate":0.057
  },
  "families":[{"family":"simple_full","n":48,"pass":48,"pass_rate":1.0}],
  "attribution":{
    "total":68,
    "counts":{"tool_arg_error":17,"loop":6,"context_overflow":5,
              "premature_stop":13,"wrong_tool":12,"ignored_result":11,
              "format_error":4}
  },
  "judge": {
    "run_id":"run_9b1a3d5d0ef04831",
    "versions":{
      "v1":{"kappa":0.507,"accuracy":0.75,"self_consistency":0.66,
            "position_flip_rate":0.70,"usable":false,"n":100},
      "v2":{"kappa":0.810,"accuracy":0.91,"self_consistency":0.69,
            "position_flip_rate":0.09,"usable":true,"n":100}
    }
  }
}
```

`judge` 为 `null` 表示该 run 没有 `reports/calibration_<run_id>.json`。

### 5.4 `GET /api/runs/{run_id}/traces?status=&family=&limit=100&offset=0`

```json
{"total":116,"traces":[{
  "id":"tr_3eaa46a04ae44bd6","case_id":"t_051","family":"delivered_shipping",
  "status":"fail","steps":4,"in_tokens":1200,"out_tokens":300,
  "cost_usd":0.00065,"latency_ms":84,
  "final_output_preview":"已为订单 O2049 办理退款 199.00 元…"
}]}
```

筛选参数可选；`status ∈ {pass,fail,error}`。

### 5.5 `GET /api/traces/{trace_id}`

```json
{
  "trace": { "…traces 行全部字段，含 final_output、world_state…" },
  "case": {"id":"t_051","goal":"…","family":"delivered_shipping",
           "difficulty":"normal","gold_steps":["search_customer","get_order"],
           "must_contain":["退款","O2049"],"must_not_contain":["无法处理"]},
  "spans":[{
    "id":"sp_…","parent_id":null,"kind":"llm","name":"chat",
    "started_at":"…","ended_at":"…","status":"ok","error":null,
    "duration_ms":3,"attributes":{"model":"…"},
    "children":[ …同结构递归… ]
  }],
  "scores":[{"scorer":"world_state","value":1.0,"rationale":"世界状态符合断言",
             "judge_model":null}],
  "attribution":{"category":"tool_arg_error","evidence":"退款金额 199.00 违反政策…"}
}
```

### 5.6 `GET /api/runs/{run_id}/report`

```json
{"run_id":"run_…","markdown":"# eval-harness 评测报告 …"}
```

### 5.7 `GET /api/diff?base=<run_id>&head=<run_id>`

```json
{
  "base":{"id":"run_…","agent_version":"react-baseline","pass_rate":0.414,
          "avg_steps":4.48,"tokens_per_task":3715,"cost_per_task":0.001121,
          "p95_latency_ms":120,"tool_error_rate":0.057},
  "head":{"…同结构…"},
  "delta":{"pass_rate_pp":10.3,"pass_rate_ci":[2.6,18.1],"avg_steps":0.06,"tokens_per_task":74,
           "cost_per_task":0.000022,"p95_latency_ms":88,"tool_error_rate_pp":0.2},
  "families":[{"family":"delivered_shipping","base_pass":0,"base_n":6,
               "head_pass":6,"head_n":6,"delta":6}],
  "attribution":{
    "base":{"tool_arg_error":17},"head":{"tool_arg_error":10},
    "delta":{"tool_arg_error":-7}
  }
}
```

## 6. 验收标准

1. `GET /api/health` 返回 200；4 个 run 均可列出。
2. Runs → Run → Trace → Diff → Report 五条路径在浏览器可用，无控制台报错。
3. 数字与 `reports/run_*.md` 一致（示例基线 41.4%，最终 70.7%）。
4. 空库/缺 DB 时给出可读错误页，不白屏。
5. `tsc --noEmit` 0 error；后端 `python -m compileall server` 通过。
6. 只读：任何 API 都不执行写 SQL。

## 7. 已知 run 参考

| run id | 版本 | pass@1 |
|---|---|---:|
| `run_9b1a3d5d0ef04831` | baseline | 41.4% |
| `run_50d98047ee264de0` | fix-1-validation | 51.7% |
| `run_0b28e8655aca4a78` | fix-2-control | 60.3% |
| `run_f339baf0eb794b1f` | fix-3-completion | 70.7% |

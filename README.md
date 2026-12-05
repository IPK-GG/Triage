# eval-harness

[![CI](https://github.com/IPK-GG/Triage/actions/workflows/ci.yml/badge.svg)](https://github.com/IPK-GG/Triage/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/IPK-GG/Triage)](https://github.com/IPK-GG/Triage/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

仓库：<https://github.com/IPK-GG/Triage>

> 给一个**故意不健壮**的客服 ReAct Agent 搭一套能解释失败、量化判断可信度、并在固定模型响应下做可复现消融的评测平台。
>
> 项目的价值不是平台本身，而是：**用平台把一个 Agent 从 41.4% 修到 94.8%**——前三轮每轮只改一个变量到 70.7%，第四轮补能力到 94.8%，且陌生人 clone 后能复现全部数字。

> [!NOTE] 定位
> 这是一个 **LLM Agent 评测工程**项目：评测协议、失败归因、judge 校准、可复现消融是主线；Web 控制台是证据展示层。
> 简历条目、STAR 叙事与面试问答见 [docs/RESUME.md](docs/RESUME.md)。

```
Agent (被测) ──SDK埋点──▶ Tracer ──▶ SQLite (runs/traces/spans/scores)
                              │
                    cassettes/ (record / replay，锁死模型侧)
                              │
        ┌──────────┬──────────┼───────────┬──────────────┐
     Runner     Scorer     Judge 校准   失败归因       Report + run diff
```

![Demo](docs/demo.gif)

> 7 帧演示：评测运行 → Run 详情（归因 / κ）→ Trace 证据 → Run diff → Playground（原始版多退 20 元运费）→ 报告。由 `scripts/make_demo_gif.py` 从真实运行截图生成。

## 结果（可复现）

数据集 116 条，主指标 = SQLite 世界状态 + 关键词，全部确定性。

| 版本 | 唯一变量 | pass@1 | 失败归因 top |
|---|---|---:|---|
| `baseline` | 原始 ReAct（无校验/无循环检测/无上下文管理/无完成度检查） | **41.4%** (48/116) | 参数错误 17、完成度 13、工具选错 12 |
| `fix-1-validation` | 工具参数 JSON Schema + 退款政策校验层 | **51.7%** (60/116) | 参数错误 17→10 |
| `fix-2-control` | 循环检测 + 瞬时错误重试 + 上下文压缩 | **60.3%** (70/116) | 循环 6→0，溢出 5→0 |
| `fix-3-completion` | 退款完成度不变量 + 解析修复 | **70.7%** (82/116) | 完成度 13→0，格式 4→0 |
| `fix-4-capability` | 前置计划（工单/聚合）+ 拒赔后通知 | **94.8%** (110/116) | 仅多订单歧义 6 |

前三轮只动 scaffold（41.4 → 70.7）；第四轮是**能力扩展**：工单/聚合任务先查 `query_sql`，拒赔/订单不存在也必须邮件告知客户，只剩“多订单按商品消歧”6 条。模型侧由 2,034 条 cassette 锁死。

> 统计口径：单轮 pass@1 报告 **95% Wilson CI**；run diff 报告 **paired bootstrap 95% CI**。baseline → v4：**+53.4 pp（95% CI +44.8–+62.9）**；fix-3 → v4：**+24.1 pp（+17.2–+31.9）**，区间均不跨 0。

### 真实模型（DeepSeek）

| 组合 | pass@1 | 95% CI | 成本 |
|---|---:|---|---:|
| mock baseline | 41.4%（48/116） | 32.8–50.5% | $0 |
| mock v4 | 94.8%（110/116） | 89.2–97.6% | $0 |
| **DeepSeek v4（全量）** | **100%（116/116）** | 96.8–100% | **$0.279** |

20 条分层 smoke 的对照：mock baseline 40% → mock fix-3 70%；DeepSeek baseline 80% → fix-3 95%。全量 100% 说明这套 116 条任务对 `deepseek-chat` 已**饱和**，下一步应加更难的边界任务，而不是继续堆 guard。细节见 [docs/LIVE_SMOKE.md](docs/LIVE_SMOKE.md)。

### 失败归因（确定性规则，跑在 span 树上）

| 类别 | baseline | fix-3 | v4 |
|---|---:|---:|---:|
| `tool_arg_error` 参数/政策错误 | 17 | 10 | 0 |
| `ignored_result` 工具结果被忽略 | 11 | 6 | 6 |
| `loop` 同工具同参数连续 ≥3 次 | 6 | 6 | 0 |
| `wrong_tool` 与 gold 轨迹工具集偏离 | 12 | 12 | 0 |
| `premature_stop` 必需步骤未做即结束 | 13 | 0 | 0 |
| `context_overflow` 上下文溢出 | 5 | 0 | 0 |
| `format_error` 输出无法解析 | 4 | 0 | 0 |

### Judge 校准（100 条分层抽样：40 pass / 40 fail / 20 边界）

| judge | Cohen's κ | 准确率 | 自一致率 (T=0.7×3) | 位置翻转率 | 结论 |
|---|---:|---:|---:|---:|---|
| `v1` 整体打分 1–5 | **0.507** | 75.0% | 66.0% | 70.0% | κ<0.6，**不可用** |
| `v2` rubric 逐项核对 | **0.810** | 91.0% | 69.0% | 9.0% | 可用，但只作次要维度 |

这就是项目的主张：**主指标永远是确定性的世界状态；judge 的可信度必须先用 κ 量化，不可信就不用它下结论。**

## 快速开始

```bash
# 只依赖标准库 + httpx（离线 mock 不需要 httpx）
python --version   # 3.11+

# 完整复现：4 个版本 + 报告 + 对比 + judge 校准（replay，秒级）
python -m evalharness ladder --mode replay --calibrate

# 单跑 / 出报告 / 对比 / 校准
python -m evalharness run --agent baseline --mode replay
python -m evalharness report --run <run_id>
python -m evalharness diff --base <run_id_a> --head <run_id_b>
python -m evalharness calibrate --run <run_id> --n 100
python -m evalharness judge --run <run_id> --version v2   # 全量轨迹打分（次要维度）
python -m evalharness list
```

第一次真跑（没有 cassette）用 `--mode record`；之后 `--mode replay` 保证模型侧完全一致。
接真实模型：`python -m evalharness run --backend openai --model deepseek-chat`（需 `DEEPSEEK_API_KEY`）；先看 [docs/PROVIDERS.md](docs/PROVIDERS.md) 的估费与 `--dry-run`。

## Web 控制台（可选）

只读浏览 runs、trace、7 类归因、judge 校准、run diff 与报告；外加一个可以直接和 Agent 对话的 **Playground**（真实调用工具、修改业务库，可切换原始版/修复版对比行为）。

```bash
# 1) 启动只读 API（仓库根目录）
python -m uvicorn server.app:app --host 127.0.0.1 --port 8000

# 2) 构建前端（另一个终端）
cd web
npm install --ignore-scripts
npm run build
```

打开 <http://127.0.0.1:8000>。接口契约见 [docs/web/CONTRACT.md](docs/web/CONTRACT.md)，Playground 设计见 [docs/web/PLAYGROUND.md](docs/web/PLAYGROUND.md)，UI 规范见 [docs/ui/DESIGN.md](docs/ui/DESIGN.md)。

![Runs](docs/ui/screenshots/runs.png)

![Run detail](docs/ui/screenshots/run.png)

![Trace](docs/ui/screenshots/trace.png)

![Diff](docs/ui/screenshots/diff.png)

![Playground](docs/ui/screenshots/playground.png)

验收：`python -m unittest qa.test_api -v`（50 条契约/只读/安全/Playground 测试），浏览器回归 `cd web && npm run e2e`（Playwright + 本机 Edge，24 项检查），报告见 [qa/REPORT.md](qa/REPORT.md)。

## 目录

```
evalharness/          # 平台
  sdk.py              # Tracer / Trace / Span（parent_id 构成 span 树）
  db.py schema.sql    # SQLite WAL：runs / traces / spans / scores
  cassette.py         # key = sha256(model|messages|tools|temperature|seed|max_tokens)，剔除易变字段
  llm.py              # OpenAI 兼容后端 + 确定性 mock 后端
  runner.py           # 并发 / 断点续跑 / 单 case 失败不中断
  scorers.py          # world_state / must_contain / must_not_contain / tool_trajectory
  attribution.py      # 7 类失败归因（固定优先级）
  judge.py            # judge v1/v2 + κ / 自一致 / 位置偏差
  report.py           # Markdown 报告 + run diff（终端表格）
agent/                # 被测对象：约 300 行 ReAct + 三个修复版本
sandbox/              # SQLite 业务库（customers/orders/tickets/refunds/emails）+ 5 个工具 + 退款政策
dataset/              # v1.jsonl（116 条）+ 生成器
server/               # 只读 FastAPI 控制台 API + 交互式 Playground
web/                  # React 19 + Vite 7 + TS 控制台（6 条路由 + Playwright E2E）
qa/                   # 契约测试、只读/安全审查、验收报告
docs/web/             # 接口与页面契约（含 PLAYGROUND.md）
docs/ui/              # UI 规范、tokens、运行截图
docs/RESUME.md        # 简历条目、STAR 叙事、面试问答、演示脚本
Dockerfile.console    # 控制台多阶段镜像（Node 构建 + Python 只读服务）
docker-compose.console.yml  # 独立 compose 项目 triage-console，端口 8010
cassettes/            # 2,034 条录制的模型响应（replay 的固定模型侧）
reports/              # 每轮报告、run diff、judge 校准 JSON
calibration/          # 分层抽样的标注文件（rubric 标注器生成）
tests/                # 48 个单测：cassette / scorer / 归因 / κ / 统计 / provider 协议 / replay
scripts/              # 复现与 CI 门禁
```

## 三个关键设计

**1. 主指标确定性。** pass = `world_state` ∧ `must_contain` ∧ `must_not_contain`。世界状态直接读任务结束后的 SQLite：退款记录（订单号+金额）、邮件数量、订单状态。同一份代码重跑，判定逐条一致。

**2. record/replay 锁死模型。** 每个请求先剔除时间戳/随机 id 等易变字段再 hash；工具返回的 id 也做成确定性序列号，否则随机 id 会进入下一轮 prompt，cassette 永远对不上。这样「改 Agent 不改模型」才是真消融。

**3. 归因先规则、LLM 只兜底。** `loop` 看同工具同参数的连续重复；`context_overflow` 看 `finish_reason=length` / 请求字符数；`tool_arg_error` 看工具错误码 + 用同一份 `policy.py` 复算退款金额；`ignored_result` 看「工具已说已退款仍再退」；`wrong_tool` 对比 gold 工具集。优先级固定，报告可复算。

## 三轮修复做了什么

- **R1 校验层**：调用工具前按 JSON Schema 校验参数，并按 `policy.py` 复算可退金额；拦截超退、重复退款、超窗口。归因里 `tool_arg_error` 从 17 降到 10。
- **R2 控制流**：同工具同参数连续 3 次即阻断并注入 `LOOP_BREAK`；对 `TRANSIENT_DB_LOCK` 做有界重试；观测超过阈值时压缩为「前 8 条 + 截断标记」。`loop` 与 `context_overflow` 归零。
- **R3 完成度与解析**：退款发生后强制「已邮件通知客户」；JSON 解析失败注入 `FORMAT_REPAIR` 重试。`premature_stop` 与 `format_error` 归零。

最终仍失败 6 条，全部是**多订单按商品消歧**：客户只说“上周买的降噪耳机”，需要先匹配商品再定位订单，属于平台不替 Agent 做的业务判断。前三轮的长尾（工单路由、聚合统计、订单不存在、拒赔安抚）已在 v4 修复，报告里能逐条解释。

## 诚实边界

- 离线链路使用确定性 mock 模型（`evalharness/mock_model.py`）：它按脚本扮演一个「平庸客服」，会超退、会重复调用、会忽略工单表。它让全部数字可复现，但不代表真实 LLM 的分布；接真实模型只需换 backend，评测协议不变。
- `calibration/labels.jsonl` 由确定性 rubric 标注器生成，是「人工标注」的可复现代理，不是真人有标注。κ 管线与标签来源解耦：把真人标签按同结构放进去即可重算。
- 不做 Web UI、不接 OTel SDK、不上 Postgres；报告是 Markdown + 终端表格。

## 与 Langfuse / LangSmith / promptfoo 的区别

它们做采集与展示，告诉你「这次失败了」。这里做三件它们不做的事：**轨迹级失败归因**（为什么失败）、**判断可信度校准**（这个判断本身有多可信：κ / 自一致 / 位置偏差）、**固定模型响应下的可复现消融**（改一个变量，数字可比）。

## 工程验证

| 层 | 命令 | 结果 |
|---|---|---|
| 评测平台单测 | `python -m unittest discover -s tests -t .` | 48 passed |
| 控制台契约 / 只读 / 安全 | `python -m unittest qa.test_api -v` | 50 passed |
| 浏览器 E2E | `cd web && npm run e2e` | 24 checks passed |
| 复现门禁 | `python scripts/ci_check.py` | 48/116、82/116、κ 断言通过 |
| 容器 | `docker compose -f docker-compose.console.yml up -d` | healthy，只读挂载验证通过 |

## 协作与环境

- 分支 / 提交 / PR / 发布流程：[CONTRIBUTING.md](CONTRIBUTING.md)
- Dev / Test / Staging / Prod 定义与晋级门禁：[docs/ENVIRONMENTS.md](docs/ENVIRONMENTS.md)
- 安全模型与漏洞报告：[SECURITY.md](SECURITY.md)
- 版本记录：[CHANGELOG.md](CHANGELOG.md)
- Production overlay（关闭 Playground、根文件系统只读）：
  `docker compose -f docker-compose.console.yml -f docker-compose.prod.yml up -d`

## 测试与 CI

```bash
python -m unittest discover -s tests -t .
python scripts/ensure_fixture.py    # 首次/CI：还原固定评测库
python -m unittest qa.test_api -v
python scripts/ci_check.py   # replay 全量 + 断言 41.4% / 70.7% / κ（fixture 四轮），CI 用
cd web && npm run e2e        # Playwright + 本机 Edge，24 项浏览器回归
```

也可以直接用 `make test` / `make qa` / `make e2e` / `make reproduce` / `make docker-up`。

## Docker（两种用途，互相独立）

### 1. Web 控制台（推荐，独立 compose 项目）

```bash
docker compose -f docker-compose.console.yml up -d --build
# 打开 http://127.0.0.1:8010
docker compose -f docker-compose.console.yml down   # 只停这一个项目
```

Test/QA 环境（独立项目、独立卷、端口 8011）：

```bash
docker compose -f docker-compose.test.yml up -d --build
# http://127.0.0.1:8011
docker compose -f docker-compose.test.yml down
```

> 首次使用先在仓库根目录生成评测数据（`data/eval.db` 不在 git 中）：
> `python -m evalharness ladder --mode replay --calibrate`。

- 项目名固定为 `triage-console`，容器名 `triage-console`，端口 `8010`，不占用 8000/8080/3307/6379 等已有服务；
- `./data` 与 `./reports` 以**只读**方式挂载，容器无法写评测数据；Playground 的运行状态写入独立 volume `triage-console_triage-state`；
- 不改动宿主机上其他 compose 项目（`deploy` / `docker` / `eom-2` / `eom-2-production`）；
- 本机 Docker Hub 解析经过不可用镜像，compose 默认用 daocloud 镜像源；可直连时用 `.env` 覆盖（见 [.env.example](.env.example)）；
- 镜像已发布到 GHCR：`docker pull ghcr.io/ipk-gg/triage:main`。

### 2. 评测 CLI 镜像（可选）

```bash
docker build -t triage-eval .
docker run --rm -v "%cd%/reports:/app/reports" triage-eval
# 等价于 python -m evalharness ladder --mode replay --calibrate
```

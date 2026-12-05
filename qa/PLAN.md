# Triage Web 控制台 — QA 验收计划与矩阵

- 契约基准：`docs/web/CONTRACT.md`（v1，冲突时以契约 §6 验收标准为准）
- 数据基准：`data/eval.db`（只读）、`dataset/v1.jsonl`、`reports/*.md`、`reports/calibration_run_9b1a3d5d0ef04831.json`
- 执行入口：`python -m unittest qa.test_api -v`（工作目录 = 仓库根）
- 证据存放：`qa/PLAN.md`（本文件）、`qa/test_api.py`（自动化）、`qa/review.md`（代码审查）、`qa/REPORT.md`（结论）
- 环境事实（已核实）：Python 3.14.7 + FastAPI 0.162.0 + starlette 1.10.0 + httpx 0.28.1；pytest 未安装 → 只用 `unittest`；Node v24.21.0；`data/eval.db` journal_mode=WAL、perf quick_check=ok、116 traces / 4 runs / 7800 spans / 2072 scores。
- 约束：不修改 `server/ web/ docs/`，不 commit；沙箱内不跑 `npm run build/dev`，前端只做 `tsc --noEmit`。

## 0. 通过/阻断判定规则

| 判定 | 条件 |
|---|---|
| **PASS** | 自动化用例全绿（允许因实现缺失而显式 skip 的条目，但必须写明原因）；只读审查无 P0/P1 问题；数字与 reports 一致；类型检查 0 error |
| **CONDITIONAL PASS** | P0 全绿，存在 P2/P3 问题（如契约示例数字歧义、CORS 缺失、preview 截断长度未定义）且有书面建议 |
| **BLOCKED / FAIL** | 任一 P0 失败：写 SQL / 非只读打开 DB / 路径穿越可读任意文件 / SQL 注入 / 关键数字错 / 404 缺失 / 缺 DB 返回 500 而非可读错误 / `tsc` 报错 |

优先级：P0 = 数据正确性 + 只读 + 安全；P1 = 契约端点/错误码/页面路由；P2 = 契约字段细节、示例数字歧义；P3 = 可读性/文档。

## 1. 验收矩阵

### A. 契约端点（P0/P1）

| # | 检查项 | 判定方法 | 证据 | 级别 |
|---|---|---|---|---|
| A1 | `GET /api/health` 200，`{status:"ok", db:"data/eval.db", runs:4}` | TestClient GET，断言 status/json 字段与 runs=4 | 用例 `ContractHealthTests.test_health` | P0 |
| A2 | `GET /api/runs?limit=50` 200，4 个 run 全列出，字段齐全（id/created_at/agent_version/agent_key/dataset_version/model/status/n_traces/n_pass/pass_rate/config_hash/git_sha） | 断言 4 个 id 集合 = 契约 §7 四个 run；逐字段类型检查；n_traces=116、n_pass 与 DB 一致 | `ContractRunsTests.test_runs_list_*` | P0 |
| A3 | `GET /api/runs/{run_id}` 200，结构含 `run/metrics/families/attribution/judge` | 断言 5 个顶层 key、metrics 的 12 个字段、families 每项 {family,n,pass,pass_rate}、attribution {total,counts} | `ContractRunDetailTests.*` | P0 |
| A4 | `GET /api/runs/{run_id}/traces` 200，`{total,traces}`，traces 字段齐全（含 `final_output_preview`） | 断言 total=116；每条字段子集；preview 为 str 且为 final_output 的前缀（≥20 字符） | `ContractTracesTests.*` | P0 |
| A5 | traces 过滤 `status=`（pass/fail/error） | status=pass→total 48 且全部 pass；fail→68；error→0；非法值返回 4xx 而非 500 | 同上 | P0 |
| A6 | traces 过滤 `family=` | family=simple_full→total 48；delivered_shipping+fail→6 | 同上 | P0 |
| A7 | traces 分页 `limit`/`offset` | limit=10→len 10 且 total 仍 116；offset=110→len 6；offset>total→空列表 | 同上 | P1 |
| A8 | `GET /api/traces/{trace_id}` 200，结构含 `trace/case/spans/scores/attribution`，trace 为 traces 行全部字段（含 final_output、world_state） | 对已知 fail trace `tr_1fea53eca3a84db7`（case t_049）逐字段断言；trace 键集合 ⊇ DB 列集合 | `ContractTraceDetailTests.*` | P0 |
| A9 | span 树父子关系 | 递归拍平树：id 集合 == DB 该 trace 的 span id 集合；每个节点 `parent_id` 与 DB 一致；无重复、无孤儿；根节点 parent_id 为 null；duration_ms≥0；attributes 为 dict | 同上 | P0 |
| A10 | `GET /api/runs/{run_id}/report` 200，`markdown` 为 `reports/run_<id>.md` 全文 | 断言以 `# eval-harness` 开头、含 `41.4%`、`48/116`、`| `tool_arg_error` | 17 |`、`κ` 表 | `ContractReportTests.*` | P0 |
| A11 | `GET /api/diff?base=&head=` 200，结构 base/head/delta/families/attribution | base=baseline、head=final：pass_rate_pp≈29.3、families.delivered_shipping 0/6→6/6 Δ6、attribution.tool_arg_error 17→10 Δ-7 | `ContractDiffTests.*` | P0 |
| A12 | 404：未知 run / 未知 trace / 未知 run 的 report / diff 未知 id / 未知路径 | 全为 404 且 body 为 `{"detail": "..."}`（不白屏、不 500） | `ContractErrorTests.*` | P0 |
| A13 | 缺 DB 时 503 | 用 factory/环境变量把 DB 指向不存在的路径，`/api/runs` 返回 503 且 detail 可读；`/api/health` 不 500 | `ContractErrorTests.test_missing_db_returns_503` | P0 |
| A14 | 契约偏差扫描 | 对照契约 §5 逐端点核对字段名/类型；记录多字段、少字段、示例值歧义 | `qa/review.md` §7、`qa/REPORT.md` | P1 |

### B. 数字一致性（P0）

| # | 检查项 | 判定方法 | 证据 |
|---|---|---|---|
| B1 | baseline `run_9b1a3d5d0ef04831` pass_rate≈0.414（±0.002） | dtype=float，`abs(x-0.4138)<=0.002`；同时 n=116/n_pass=48/n_fail=68/n_error=0 | 用例 + `reports/run_9b1a3d5d0ef04831.md` |
| B2 | final `run_f339baf0eb794b1f` pass_rate≈0.707（±0.002） | `abs(x-0.7069)<=0.002`；n_pass=82 | `reports/run_f339baf0eb794b1f.md` |
| B3 | 基线 metrics 与报告一致 | avg_steps 4.4828±0.01、tokens_per_task 3714.92±1、cost_per_task 1.120989e-3±1e-5、total_cost 0.130035±1e-5、p50 90.5±1.5、p95 120.5±1.5、tool_error_rate 0.0569±0.002 | 同上 |
| B4 | 失败归因 17/13/12/11/6/5/4，total=68 | counts 精确相等：tool_arg_error 17、premature_stop 13、wrong_tool 12、ignored_result 11、loop 6、context_overflow 5、format_error 4；且 sum(counts)==total==68 | 用例；期望值由 `evalharness.attribution` 对 DB 只读复算得出，与报告互证 |
| B5 | 分族 13 族、n 合计 116、simple_full 48/48=1.0 | 逐族 (n,pass) 精确断言 | `reports/run_9b1a3d5d0ef04831.md` §3 |
| B6 | judge 校准：baseline 有 v1 κ=0.5071/usable=false、v2 κ=0.8104/usable=true、n=100 | 断言 judge 非 null、两版本、κ±0.001、usable 布尔 | `reports/calibration_run_9b1a3d5d0ef04831.json` |
| B7 | final 无校准文件 → `judge: null` | 断言 `judge is None` | 契约 §5.3 末句 |
| B8 | diff 数字与 `reports/diff_*.md` 一致 | pass_rate_pp、avg_steps Δ、tokens Δ、p95 Δ、tool_error_rate_pp 与 DB 复算值比对；families 13 族；attribution 7 类 | `reports/diff_run_9b1a3d_run_50d980.md` 等 |

### C. 只读性（P0）

| # | 检查项 | 判定方法 | 证据 |
|---|---|---|---|
| C1 | 代码审查：`server/**` 无 INSERT/UPDATE/DELETE/DDL/PRAGMA 写、无 `executescript`、无 `commit()` 写路径 | 正则扫描 + 人工逐行审 `server/app.py` | `qa/review.md` §1 |
| C2 | SQLite 以只读 URI 打开（`mode=ro`）或查询期 `query_only` | 审查连接串 / `PRAGMA query_only=ON`；测试侧不依赖 | `qa/review.md` §1 |
| C3 | GET 风暴后 DB 未被改动 | 基线指纹（mtime_ns、size、sha256、runs/traces/spans/scores 行数与 id 校验和）→ 打全部只读端点 + 404 + diff + report → 复测指纹完全一致；data/ 下无新增非 `-wal/-shm` 文件 | `ReadOnlyTests.test_get_requests_do_not_mutate_db` |
| C4 | 所有 API 响应无写操作痕迹 | 对全部响应文本做正则扫描（INSERT INTO/UPDATE…SET/DELETE FROM/DROP|CREATE|ALTER TABLE/TRUNCATE），并检查无 `inserted/updated/deleted/committed` 键 | `ReadOnlyTests.test_responses_have_no_write_traces` |
| C5 | 只读查询无表锁风险 | 审查是否长事务/是否 `BEGIN IMMEDIATE`；只读连接 + WAL，读不阻塞写 | `qa/review.md` §1 |

### D. 安全（P0）

| # | 检查项 | 判定方法 | 证据 |
|---|---|---|---|
| D1 | 路径穿越：`/api/runs/{run_id}/report` 只读 `reports/run_<run_id>.md` 且 run_id 必须存在于 DB | 送 `..%2F..%2FREADME`、`..%2f..%2fdata%2feval.db`、`run_x/../../etc/passwd`、NUL、超长 id → 全部 404；响应不得含非报告内容（如 `PYTHON`/`SQLite format 3`） | `ContractReportTests.test_report_path_traversal_blocked`、`qa/review.md` §2 |
| D2 | SQL 注入：路径/查询参数不拼接 SQL | 审查是否全参数化 `?`；测试送 `' OR '1'='1`、`1;DROP TABLE runs;--` 到 run_id/trace_id/family/status → 404/400/422 且后续请求仍正常（库未坏） | `qa/review.md` §3；`ContractErrorTests.test_sql_injection_strings_are_inert` |
| D3 | XSS：报告 markdown 渲染 | 审查前端是否用 `marked` + `dangerouslySetInnerHTML` 且未净化 → 标记 P1；测试侧断言服务端 report 不改写内容（原文透传），并在 review 中给净化建议 | `qa/review.md` §4 |
| D4 | CORS 仅限本地 dev 源 | 审查 allow_origins 是否 `http://localhost:5173`/`127.0.0.1:5173`，禁止 `*` + credentials 组合 | `qa/review.md` §5 |
| D5 | 不暴露任意文件/目录列表 | 审查静态文件挂载是否限制在 `web/dist`，`/api` 不返回路径列表 | `qa/review.md` §6 |

### E. 前端与类型检查（P1）

| # | 检查项 | 判定方法 | 证据 |
|---|---|---|---|
| E1 | 路由与契约 §4 一致 | 审阅 `web/src` 路由表：`/`→`/runs`、`/runs`、`/runs/:runId`、`/runs/:runId/traces/:traceId`、`/diff?base=&head=`、`/reports/:runId` | `qa/review.md` §8 |
| E2 | API 类型与契约匹配 | 审阅 `web/src/types.*`/`api.*`：字段名、可空性（git_sha、judge、attribution、ended_at、error）、数值单位 | 同上 |
| E3 | `tsc --noEmit` 0 error | `node web/node_modules/typescript/bin/tsc --noEmit -p web`（依赖已装才可执行） | 命令输出 |
| E4 | 空库/缺 DB 不白屏 | 审查错误边界/loading/error 分支；无法起 dev server，故以代码审查 + 503 用例佐证 | `qa/review.md` §9 |

### F. 运行与集成（P1）

| # | 检查项 | 判定方法 | 证据 |
|---|---|---|---|
| F1 | `python -m compileall server` 通过 | 命令退出码 0 | 命令输出 |
| F2 | 后端可导入、TestClient 不绑端口即可跑 | `from server.app import app` 成功 | 测试 setUpClass |
| F3 | 静态托管 `web/dist` 时 `/`→`/runs` 可达（fallback index.html） | 审查 `app.mount`/`FileResponse` 与 SPA fallback；无 dist 时跳过 | `qa/review.md` §6 |
| F4 | 端口/代理：dev 5173 `/api`→8000 | 审查 `web/vite.config.ts` proxy 与 `server` 端口 | 同上 |

## 2. 已知契约歧义（需 lead 决策，不据此判失败）

1. **p50 延迟**：§5.3 示例 `p50_latency_ms: 85`，但 `reports/run_9b1a3d5d0ef04831.md` 与 DB 复算均为 **90.5ms（报告取整 90）**。按 §6.3「数字与 reports 一致」判 90.5，测试容差 ±1.5。
2. **`tool_error_rate_pp` 量纲**：§5.7 示例 `0.2`，DB 复算为 −0.67（百分点）或 −0.0067（比率）。测试接受两者中任一（比对 `abs(x-(-0.67))<=0.05 or abs(x-(-0.0067))<=0.0005`），并在 review 中建议契约写明。
3. **`final_output_preview` 截断长度未定义**：测试只要求是 `final_output` 的前缀（≥20 字符），不锁长度。
4. **`world_state` 类型未定义**：DB 存 JSON 文本；契约 5.5 说「含 world_state」。测试接受 dict 或可解析 JSON 字符串。
5. **runs 排序未写死**：测试接受 created_at 升序或降序中任一自洽顺序，但要求 4 条齐全。
6. **span 树在真实数据中无嵌套**：`data/eval.db` 7800 条 span 的 `parent_id` 全为 NULL → 无法用真实数据验证「可折叠嵌套」。测试以「拍平后与 DB 逐行一致」的不变量兜底；嵌套渲染只能靠代码审查（记为 P2 验证盲区）。

## 3. 执行顺序

1. 阶段 A（不依赖实现）：本文件 + `qa/test_api.py` + `qa/review.md`。
2. 阶段 B：轮询 `server/app.py`、`web/package.json`（每 20s，≤15min）。
3. 实现出现后：`python -m unittest qa.test_api -v` → 审查 `server/app.py` → `tsc --noEmit` → 数字对照 reports → `qa/REPORT.md`。
4. 若 15 分钟未出现：`qa/REPORT.md` 写 **BLOCKED** + 缺失文件清单，结束（不空转）。

## 4. 证据可复现命令

```bash
python -m unittest qa.test_api -v                     # 契约/数字/只读
python -m unittest qa.test_api.ContractRunDetailTests -v   # 单类
python -m compileall -q server && echo COMPILEALL_OK
node web/node_modules/typescript/bin/tsc --noEmit -p web
```

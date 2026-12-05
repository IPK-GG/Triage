# 代码审查 · Triage Web Console

- 审查对象：`server/app.py`（725 行）、`web/src/**`、`docs/web/CONTRACT.md`
- 方法：逐行阅读 + 正则扫描 + `qa/test_api.py` 黑盒验证 + `tsc --noEmit`
- 结论：**无条件通过（P0/P1 全绿）**；P2/P3 见 §6。

## 1. 只读性（P0）

| 检查 | 结果 | 证据 |
|---|---|---|
| SQLite 只读打开 | ✅ | `ReadStore.__init__`：`file:...?mode=ro`，URI 连接 |
| 无写 SQL | ✅ | `server/` 全文无 `INSERT/UPDATE/DELETE/DROP/CREATE/ALTER`；`ReadStore` 只有 `SELECT` |
| 无 `executescript` / `commit()` | ✅ | 连接只用于查询，无事务提交 |
| 报告只读已知文件 | ✅ | 先 `store.get_run(run_id)` 校验存在，再读 `reports/<run_id>.md` |
| GET 风暴后 DB 不变 | ✅ | `qa.test_api.ReadOnlyTests.test_get_requests_do_not_mutate_db`：size / mtime_ns / sha256 / 行数 / id 校验和 / journal_mode 全一致 |

> 说明：`/api/health` 的 `ReadStore` 在 `mode=ro` 下执行 `PRAGMA journal_mode` 只是读取当前值，不会切换模式；测试已验证 mtime 不变。
>
> Playground 是唯一会写数据的入口，但它只写独立的 `data/playground.db`、`data/playground_cassettes/` 与 `sandbox_tmp/playground/`；评测库 `data/eval.db` 全程只读，指纹测试覆盖。

## 2. 注入与路径（P0）

- 所有 SQL 使用 `?` 参数绑定（`get_run / traces_for_run / spans_for_trace / scores_for_trace`）。
- `status` 先做白名单校验（`pass/fail/error`），非法值 400。
- `family` 只作为 Python 侧过滤，不进入 SQL。
- 路径穿越：`/api/runs/{run_id}/report` 先查 DB；不存在的 run 直接 404，不会拼出 `../../README.md`。测试覆盖 6 种 payload（含 URL 编码与反斜杠）。
- 防御纵深（已实现）：`_load_report` 用 `^run_[0-9a-f]{16}$` 白名单校验 run id，即使未来去掉 DB 校验也不会读到 `reports/` 之外。

## 3. XSS（P1）

- 唯一 `dangerouslySetInnerHTML` 在 `ReportPage`，输入是本地 `reports/<run_id>.md`（本仓库生成），不是用户提交内容。
- 风险：若未来允许上传/编辑报告，markdown 可注入 HTML。建议届时引入 DOMPurify 或改为 `marked` + `sanitize-html`。
- 当前判定：可接受，已在页面注明“由 evalharness.report 生成”。

## 4. CORS 与暴露面（P1）

- `allow_origins` 仅 `http://localhost:5173` / `http://127.0.0.1:5173`，方法仅 `GET/HEAD/OPTIONS`，无凭证。
- 服务默认绑定 `127.0.0.1`，不对外网卡开放；启动命令在 `server/README.md` 中固定 host。
- 无认证：定位是本地只读工具，符合契约非目标；若部署到共享机器需再加反向代理鉴权。

## 5. 契约一致性（P1）

| 契约 | 实现 | 判定 |
|---|---|---|
| 5.1 health | `{status, db, runs}` | ✅ |
| 5.2 runs | 字段齐全，`pass_rate` 3 位小数 | ✅ |
| 5.3 run detail | `run/metrics/families/attribution/judge` | ✅ |
| 5.4 traces | `{total, traces}`，筛选与分页 | ✅（默认 `limit=100`，与契约示例一致） |
| 5.5 trace detail | span 树 + scores + attribution | ✅ |
| 5.6 report | Markdown 原文 | ✅ |
| 5.7 diff | `base/head/delta/families/attribution` | ✅ |
| 404 / 503 | 统一 `{"detail": "..."}` | ✅ |

## 6. 非阻断问题（P2/P3）

1. **P2** `traces` 默认 `limit=100`：契约示例写 `limit=100`，但“列出全部 trace”的调用需要显式 `limit=200`。前端已显式传 200；建议在契约中注明默认值语义。
2. **P3** `docker-compose.yml` 尚未包含 `web` 服务（当前只构建评测镜像）；控制台为本地工具，不影响验收。
3. **P3** 前端 E2E 依赖本机 Edge（`playwright-core`，不下载浏览器），未接入 GitHub CI；本地 `npm run e2e` 覆盖路由、数字、键盘与移动端溢出。
4. **P3** 报告页无目录/锚点；报告较长时滚动成本略高。

## 7. 代码质量

- `server/app.py` 复用 `compute_metrics` / `summarize_run` / `classify`，未复制评分与归因规则。
- 前端 API 类型集中在 `web/src/api/types.ts`，与契约字段一一对应。
- `tsc --noEmit` 0 error；`python -m compileall server` 通过。
- 无未使用导入；组件拆分与页面职责清晰。

## 8. 复审触发条件

- 引入写接口、认证、或多用户访问时，重新评审只读与鉴权假设。
- 报告内容来源从“本地文件”变为“用户输入”时，必须增加 HTML 清洗。
- 数据量超过 10 万 span 时，重新评估每请求全量聚合的性能。

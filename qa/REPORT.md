# 验收报告 · Triage Web Console

- 日期：2026-12-05
- 范围：`server/`、`web/`、`docs/ui/`、`docs/web/CONTRACT.md`
- 结论：**PASS**（P0/P1 全绿；P2/P3 见 §6，不阻断交付）

## 1. 自动化结果

```text
python -m unittest qa.test_api
Ran 50 tests in 2.7s
OK
```

覆盖：health、runs 列表、run 详情（指标/分族/归因/judge）、traces 列表与筛选分页、trace 详情与 span 树、report、diff、404/422、缺 DB 503、注入与路径穿越、只读性指纹，以及 Playground（会话创建、修复版退款、原始版超退、多轮世界状态、删除与 404）。

> 首轮 3 个失败均为**测试自身**的假设错误，已修正：
> 1. 报告文件名写成 `run_<id>.md`，实际是 `<id>.md`；
> 2. 未传 `limit` 时按契约默认 100 条，测试却断言 116；
> 3. preview 前缀测试同样受默认 100 条限制。
>
> 修正后 44/44 通过，服务端未做任何“为测试而改”的妥协。

## 2. 关键数字核对

| 指标 | 期望（reports/） | API 实测 | 结果 |
|---|---:|---:|---|
| baseline pass@1 | 41.4%（48/116） | 0.414 | ✅ |
| final pass@1 | 70.7%（82/116） | 0.707 | ✅ |
| baseline 归因 | 17/13/12/11/6/5/4，总 68 | 完全一致 | ✅ |
| final 归因 | 10/6/12/6，总 34 | 完全一致 | ✅ |
| diff pass_rate_pp | +29.3 | +29.3 | ✅ |
| judge v1 κ / v2 κ | 0.507 / 0.810 | 0.507 / 0.810 | ✅ |
| 分族 | 13 族，simple_full 48/48 | 完全一致 | ✅ |
| 报告原文 | `reports/run_<id>.md` | 逐字节一致（strip 后） | ✅ |

## 3. 只读与安全

- SQLite 以 `mode=ro` 打开，`server/` 无写 SQL、无 `commit()`。
- GET 风暴前后：DB size / mtime_ns / sha256 / 四表行数 / id 校验和 / journal_mode 全部一致（`ReadOnlyTests`）。
- 注入 payload（`' OR '1'='1`、`1;DROP TABLE runs;--`）全部 400/404/422，family 过滤绑定参数，DB 保持完整。
- 路径穿越 6 种 payload 全部 404，未读到 `README` / `eval.db` / `/etc/passwd`。
- CORS 仅本机 5173；服务默认绑定 127.0.0.1。

## 4. 前端验收

| 检查 | 结果 |
|---|---|
| `tsc --noEmit` | 0 error |
| `npm run build`（Vite 7） | 成功，dist 344 KB JS / 11.7 KB CSS |
| 路由 | `/runs`、`/runs/:id`、`/runs/:id/traces/:id`、`/diff`、`/reports/:id` 均可直达（FastAPI SPA fallback） |
| 页面渲染 | 无头 Edge 截图 5 张，见 `docs/ui/screenshots/` |
| 交互 Playground | 直接对话、工具轨迹、世界状态；修复版退 199 vs 原始版退 259 |
| 空/错状态 | 缺 DB 时后端 503，前端 ErrorState；无 trace 时 EmptyState |
| 只读 | 界面无写操作，顶部常驻“只读” |

### 4.1 Playwright 浏览器回归（24 项，全部通过）

`web/e2e/smoke.mjs` 使用 `playwright-core` + 本机 Edge（无需下载浏览器）：

```text
runs: heading / 4 rows / final pass rate
run: agent name / pass@1 / 68 条失败 / κ 0.507 / family table
run: family filter (delivered_shipping = 6)
trace: span tree / attribution / kind badges
diff: heading / +29.3 pp / family row
report: heading / markdown rendered
playground: answer references O3001 / ReAct steps / 2 refunds
playground: baseline over-refunds 259.00 (no shipping policy)
a11y: Enter opens a run
responsive: no horizontal overflow (390×844)
console: no errors
```

E2E 首轮发现并修复了两个真实问题：

1. **Runs 列表行不可键盘操作**：只有内部链接可聚焦，`Enter` 不跳转。已给行加 `tabIndex` + `onKeyDown`（空格/回车），E2E 重新验证通过。
2. **移动端横向溢出 617px**：traces 表列宽超过 390px 视口，撑破文档。已给 `.panel` 加 `overflow-x: auto`，改为面板内滚动，E2E 断言 `scrollWidth - innerWidth <= 1` 通过。

截图核对：Runs 列表数字、Run 页归因 17/13/12/11/6/5/4 与 judge 0.507/0.810、Trace 页 span 树与 `tool_arg_error` 证据、Diff 页 +29.3 pp 与分族 +6/+8/+5/+4/+5，均与报告一致。

### 4.2 Docker 验收（独立 compose 项目）

```text
project      triage-console (独立)
image        triage-console:local（多阶段：node 构建 → python 只读服务）
container    triage-console | Up (healthy) | 0.0.0.0:8010->8000
mounts       ./data、./reports 均 read_only
```

- 容器内以非 root（uid=10001）运行；`touch /app/data/...` 与 `/app/reports/...` 均返回 `Read-only file system`。
- 健康检查通过：`GET http://127.0.0.1:8010/api/health` → `{"status":"ok","db":"data/eval.db","runs":4}`。
- 对容器跑同一套 Playwright E2E（`BASE_URL=http://127.0.0.1:8010`）→ 19 项全部通过。
- 隔离性：`docker compose ls` 新增 `triage-console (1)`，原有 `deploy (2)` / `docker (15)` / `eom-2 (2)` / `eom-2-production (4)` 状态与数量不变；未执行任何全局 `prune` / `down`。
- 镜像源：本机 Docker Hub 解析异常，compose 通过 build args 使用 daocloud 镜像；可在 `.env` 覆盖回官方镜像。

## 5. 已知限制

- E2E 依赖本机 Edge 可执行文件（`EDGE_PATH` 可覆盖），未纳入 GitHub CI（runner 无 Edge，需额外下载浏览器）。
- `traces` 默认 `limit=100`，前端显式传 200；契约已按示例实现。
- 报告页直接渲染本地 Markdown，未做 HTML 清洗（输入非用户可控）。

## 6. 建议（按优先级）

| 级别 | 建议 |
|---|---|
| P2 | 契约补充“默认 limit=100”的语义，避免“列出全部”的误解 |
| P3 | 把 Playwright E2E 接入 CI（GitHub runner 需安装 Chromium） |
| P3 | 报告页增加目录锚点，长报告可跳转 |

## 7. 复现

```bash
python -m unittest qa.test_api -v
python -m compileall -q server
cd web && node node_modules/typescript/bin/tsc --noEmit
python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

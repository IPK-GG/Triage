# 验收报告 · Triage Web Console

- 日期：2026-12-05
- 范围：`server/`、`web/`、`docs/ui/`、`docs/web/CONTRACT.md`
- 结论：**PASS**（P0/P1 全绿；P2/P3 见 §6，不阻断交付）

## 1. 自动化结果

```text
python -m unittest qa.test_api
Ran 44 tests in 2.2s
OK
```

覆盖：health、runs 列表、run 详情（指标/分族/归因/judge）、traces 列表与筛选分页、trace 详情与 span 树、report、diff、404/422、缺 DB 503、注入与路径穿越、只读性指纹。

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
| 页面渲染 | 无头 Edge 截图 4 张，见 `docs/ui/screenshots/` |
| 空/错状态 | 缺 DB 时后端 503，前端 ErrorState；无 trace 时 EmptyState |
| 只读 | 界面无写操作，顶部常驻“只读” |

截图核对：Runs 列表数字、Run 页归因 17/13/12/11/6/5/4 与 judge 0.507/0.810、Trace 页 span 树与 `tool_arg_error` 证据、Diff 页 +29.3 pp 与分族 +6/+8/+5/+4/+5，均与报告一致。

## 5. 已知限制

- 无浏览器自动化测试（沙箱无法常驻启动浏览器）；用无头 Edge 单次截图 + 类型检查 + API 契约测试替代。
- `traces` 默认 `limit=100`，前端显式传 200；契约已按示例实现。
- 报告页直接渲染本地 Markdown，未做 HTML 清洗（输入非用户可控）。

## 6. 建议（按优先级）

| 级别 | 建议 |
|---|---|
| P2 | 契约补充“默认 limit=100”的语义，避免“列出全部”的误解 |
| P3 | `_load_report` 增加 run_id 白名单，作为路径穿越的防御纵深 |
| P3 | 引入 Playwright 做真实浏览器回归（需 CI 允许浏览器安装） |
| P3 | 报告页增加目录锚点，长报告可跳转 |

## 7. 复现

```bash
python -m unittest qa.test_api -v
python -m compileall -q server
cd web && node node_modules/typescript/bin/tsc --noEmit
python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

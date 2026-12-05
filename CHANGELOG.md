# Changelog

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Added

- 单轮 pass@1 的 95% Wilson 置信区间，以及 run diff 的 paired bootstrap 95% CI；报告、API 与控制台同步展示。

## [0.2.0] - 2026-12-05

### Added

- 只读 Web 控制台：Runs / Run 详情 / Trace span 树 / Run diff / 报告，FastAPI + React 19 + Vite 7 + TypeScript。
- 交互式 **Playground**：与 Agent 多轮对话，实时查看 ReAct 轨迹与世界状态，可切换原始版/修复版对比超退行为。
- 独立 `triage-state` volume 承载 Playground 写状态；评测库 `data/eval.db` 全程只读。
- Docker 多阶段镜像与独立 compose 项目 `triage-console`（端口 8010），Production overlay 关闭 Playground 且根文件系统只读。
- Playwright + 本机 Edge 的 24 项浏览器 E2E；50 项控制台/Playground 契约与只读测试。
- 企业流程件：CONTRIBUTING、SECURITY、PR/Issue 模板、CODEOWNERS、Dependabot、Release workflow、环境晋级文档。

### Changed

- Playground 的会话状态从 `sandbox_tmp/` 移至 `TRIAGE_STATE_DIR`，便于容器挂载与环境隔离。
- 报告接口增加 `run_id` 白名单，作为路径穿越的防御纵深。

## [0.1.0] - 2026-12-05

### Added

- SQLite（WAL）评测存储：runs / traces / spans / scores，span 树还原 ReAct 轨迹。
- Tracer SDK、record/replay cassette（1,945 条）、并发 Runner（断点续跑、单 case 失败隔离）。
- 确定性世界状态评分、关键词断言、工具轨迹评分。
- 7 类失败归因（固定优先级）与 Markdown 报告、run diff。
- Judge 校准：100 条分层抽样、Cohen's κ、自一致率、位置偏差。
- 116 条任务数据集、13 个任务族；41.4% → 51.7% → 60.3% → 70.7% 三轮修复。
- 38 个平台单测与 CI replay 门禁。

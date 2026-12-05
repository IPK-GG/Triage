# Changelog

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Added

- OpenAI-compatible provider conformance tests (local fake endpoint) and an optional live smoke script with a dry-run cost estimate; real-model keys are never required in CI.
- Native `tool_calls` are converted into the harness ReAct JSON, and provider JSON extraction accepts parallel/multiple objects.
- DeepSeek live smoke on 20 stratified cases: baseline 80% → fix-3 95%, total cost $0.088; results in `docs/LIVE_SMOKE.md`.
- Agent **v4 capability round**: plan-first `query_sql` for ticket/aggregate tasks and refusal/not-found notifications; pass@1 70.7% → **94.8%** (110/116), only the 6 ambiguous multi-order cases remain. Reports and diffs regenerated; replay verdicts match.

## [0.2.1] - 2026-12-05

### Added

- 独立的 **Test/QA 环境**：`docker-compose.test.yml`，项目 `triage-console-test`，端口 8011，独立 state volume。
- 单轮 pass@1 的 95% Wilson 置信区间，以及 run diff 的 paired bootstrap 95% CI；报告、API 与控制台同步展示。
- `scripts/github_api.py`：仓库维护用 GitHub API helper，带身份校验。

### Changed

- 依赖升级：`fastapi` 0.165.0、`uvicorn` 0.55.0、`actions/setup-node` v7。
- Dependabot 配置忽略 Vite / `@vitejs/plugin-react` / TypeScript 的 major 升级，等待协调迁移。

### Security

- GitHub 自动化强制只允许 `IPK-GG` 身份；其他账号的 token 会被脚本拒绝。
- 生产 overlay 关闭 Playground、根文件系统只读、日志轮转。

## [0.2.0] - 2026-12-05

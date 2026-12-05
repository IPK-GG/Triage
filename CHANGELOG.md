# Changelog

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.3.0] - 2026-12-05

### Added

- Agent **v4 capability round**：工单/聚合任务先查 `query_sql`，拒赔与订单不存在也必须邮件告知客户；pass@1 70.7% → **94.8%**（110/116），只剩 6 条多订单歧义。报告与 diff 重新生成，replay 判定一致。
- OpenAI-compatible provider conformance tests（本地假 endpoint）+ 可选 live smoke（`--dry-run` 先估费，CI 不需要 key）。
- 原生 `tool_calls` 自动转换为 harness ReAct JSON；provider 一次输出多个 JSON 时取第一个可解析对象。
- DeepSeek 20 条分层 smoke：baseline 80% → fix-3 95%，总成本 $0.088；结果见 `docs/LIVE_SMOKE.md`。

## [0.2.1] - 2026-12-05

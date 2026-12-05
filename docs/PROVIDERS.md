# 接入真实模型

平台默认使用确定性 mock 模型，以便离线复现。接真实模型只需要换 backend，评测协议不变。

## 1. 配置

```bash
export DEEPSEEK_API_KEY=...          # 或 OPENAI_API_KEY
export OPENAI_BASE_URL=https://api.deepseek.com   # 可选，默认 DeepSeek
```

```bash
python -m evalharness run \
  --backend openai --model deepseek-chat \
  --dataset dataset/v1.jsonl --concurrency 2
```

`OpenAIBackend` 走标准 `/chat/completions`，兼容 DeepSeek、OpenAI 及任何 OpenAI-compatible 网关。

## 2. 先估费，再运行

```bash
python scripts/provider_smoke.py --dry-run
# model deepseek-chat, cases 10, estimate ~$0.0196
```

`--dry-run` 只估算、不调用。确认后：

```bash
DEEPSEEK_API_KEY=... python scripts/provider_smoke.py --limit 10
```

脚本会用 `mode=record` 把响应写入 `data/live_cassettes/`，数据库写入 `data/live.db`；不污染评测库与仓库 cassette。

> 费用参考（DeepSeek 公开价，2025-01）：输入 $0.27 / 1M tokens，输出 $1.10 / 1M tokens。10 条任务约 **$0.02（¥0.15 以内）**；116 条约 $0.23。

## 3. 离线协议测试

`tests/test_openai_backend.py` 启动本地假 `/chat/completions` 服务，验证：

- 请求体（model / messages / tools / temperature / max_tokens）与 `Authorization` 头；
- usage 解析（provider 返回的 input/output tokens 与成本）；
- 上游 500 会抛错；
- replay 命中 cassette 时不发网络请求。

CI 跑这组测试，**不需要 key、不产生费用**。

## 4. 已知边界

- judge 校准（κ=0.507/0.810）是针对 mock 模型的；真实模型下 judge 需要重新标注与校准。
- 主指标（世界状态 + 关键词）与模型无关，真实模型下仍然有效。
- 真实模型响应波动大，建议 `--concurrency 1` 起步，并保留 cassette 作为证据。
- 不要提交 `data/live*` 或任何 key；仓库只保留 mock cassette。

# Playground（交互式 Agent）

控制台除了只读评测视图，还提供一个可以**直接和 Agent 对话**的 Playground：用户输入客服诉求，Agent 真实调用 5 个工具并修改业务库；右侧实时展示 ReAct 执行轨迹与任务结束后的世界状态。

> 数据隔离：Playground 使用 `data/playground.db`、`data/playground_cassettes/` 和 `sandbox_tmp/playground/`，**不会写入评测库 `data/eval.db`**。

## 1. 页面

路由：`/playground`（顶部导航「Playground」）。

- 顶部：Agent 版本下拉（修复版 / 原始版）、新会话。
- 左栏：对话气泡、快捷示例、输入框（Enter 发送，Shift+Enter 换行）。
- 右栏：执行轨迹（`llm / tool / guard / parse / final`，可展开参数与结果）、世界状态（退款、邮件、订单状态）。
- 切换 Agent 版本会新建会话；同一会话内的追问会带上最近两轮上下文。

## 2. API

### `GET /api/playground/agents`

```json
{
  "default": "fix-3-completion",
  "agents": [
    {"key": "fix-3-completion", "label": "修复版（校验 + 控制流 + 完成度）", "description": "…"},
    {"key": "baseline", "label": "原始版（故意不健壮）", "description": "…"}
  ]
}
```

### `POST /api/playground/sessions`

请求：`{"agent": "fix-3-completion"}`（可选，默认修复版）。

```json
{
  "session_id": "s_ab12cd34ef56",
  "agent": "fix-3-completion",
  "agent_label": "修复版（校验 + 控制流 + 完成度）",
  "messages": [],
  "turns": 0,
  "world_state": {
    "refunds": [{"order_id": "O3004", "ticket_id": null, "amount": 199.0}],
    "emails": [],
    "orders": [{"id": "O3001", "status": "lost"}],
    "tickets": [{"id": "T5001", "status": "open"}]
  }
}
```

### `POST /api/playground/sessions/{session_id}/messages`

请求：`{"message": "客户 C1001 的订单 O3001 运输丢失了，请退款并通知客户。"}`

```json
{
  "session_id": "s_ab12cd34ef56",
  "agent": "fix-3-completion",
  "turn": 1,
  "answer": "已为订单 O3001 办理退款 199.00 元，处理结果已邮件通知客户…",
  "steps": [
    {
      "id": "sp_…", "kind": "tool", "name": "issue_refund",
      "status": "ok", "error": null, "started_at": "…",
      "duration_ms": 0,
      "attributes": {"args": {"order_id": "O3001", "amount": 199.0}, "result": {"…": "…"}}
    }
  ],
  "world_state": {"refunds": ["…"], "emails": ["…"], "orders": ["…"], "tickets": ["…"]},
  "messages": [
    {"role": "user", "content": "…"},
    {"role": "assistant", "content": "…"}
  ],
  "trace_id": "tr_…"
}
```

- `steps` 最多 40 条，按执行顺序；`attributes` 中的 `result` 超过 600 字符会被截断。
- 同一会话的第二条消息会带上最近两轮「用户 / 客服」上下文。
- 空消息返回 422；未知会话返回 404。

### `GET /api/playground/sessions/{session_id}`

返回当前会话的消息、轮数与最新世界状态（页面刷新后恢复用）。

### `DELETE /api/playground/sessions/{session_id}`

销毁沙箱目录并清理会话。

## 3. 演示脚本

1. 修复版 + 示例 1（O3001 丢失）→ 退款 199，发邮件；轨迹里能看到 `guard → issue_refund → send_email`。
2. 切到「原始版」+ 示例 2（O3002 已签收）→ 退款 259（未扣 20 运费），世界状态里金额明显多退。
3. 再接一句「再帮客户 C1005 的订单 O3005 退款」→ 世界状态累计两笔退款，验证多轮上下文。

## 4. 与评测链路的关系

Playground 复用同一套 `ReActAgent`、工具与沙箱，但**不参与**评测数据集与 pass@1；它是产品化的交互入口，也是面试时最直观的「Agent 真的会动手」演示。

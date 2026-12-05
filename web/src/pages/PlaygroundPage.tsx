import { useEffect, useRef, useState } from "react";
import { deleteJSON, postJSON } from "../api/client";
import type {
  ChatMessage,
  PlaygroundAgent,
  PlaygroundSession,
  PlaygroundStep,
  PlaygroundTurn,
  WorldState,
} from "../api/types";
import { useApi } from "../hooks/useApi";

const QUICK_PROMPTS = [
  "客户 C1001 的订单 O3001 运输丢失了，请按政策退款并通知客户。",
  "客户 C1002 的订单 O3002 已签收但有瑕疵，要求退款，请处理并回复客户。",
  "客户 C1004 再次要求订单 O3004 退款。",
  "客户 C1005 的订单 O3005 一直没收到，核实后退款并通知。",
];

const KIND_LABEL: Record<string, string> = {
  llm: "LLM",
  tool: "TOOL",
  guard: "GUARD",
  parse: "PARSE",
  final: "FINAL",
};

function WorldSummary({ world }: { world: WorldState | null }) {
  if (!world) return <p className="muted">还没有执行过请求。</p>;
  const statusCount = world.orders.reduce<Record<string, number>>((acc, order) => {
    acc[order.status] = (acc[order.status] ?? 0) + 1;
    return acc;
  }, {});
  return (
    <div className="world-panel">
      <div className="world-stats">
        <div>
          <span className="world-num">{world.refunds.length}</span>
          <span className="world-label">退款</span>
        </div>
        <div>
          <span className="world-num">{world.emails.length}</span>
          <span className="world-label">邮件</span>
        </div>
        <div>
          <span className="world-num">{world.orders.length}</span>
          <span className="world-label">订单</span>
        </div>
      </div>
      {world.refunds.length > 0 ? (
        <ul className="refund-list">
          {world.refunds.map((refund, index) => (
            <li key={`${refund.order_id}-${index}`}>
              <code>{refund.order_id}</code>
              <span>¥{refund.amount.toFixed(2)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">暂无退款记录。</p>
      )}
      <div className="order-chips">
        {world.orders.map((order) => (
          <span key={order.id} className={`order-chip order-${order.status}`}>
            {order.id} · {order.status}
          </span>
        ))}
      </div>
      {Object.keys(statusCount).length > 0 ? (
        <p className="footnote">
          订单状态分布：
          {Object.entries(statusCount)
            .map(([status, count]) => `${status} ${count}`)
            .join(" · ")}
        </p>
      ) : null}
    </div>
  );
}

function StepList({ steps }: { steps: PlaygroundStep[] }) {
  if (steps.length === 0) {
    return <p className="muted">发送一条请求后，这里会显示 ReAct 的每一步。</p>;
  }
  return (
    <ol className="step-list">
      {steps.map((step) => (
        <li key={step.id} className={`step-row ${step.status === "error" ? "step-error" : ""}`}>
          <span className={`kind kind-${step.kind}`}>{KIND_LABEL[step.kind] ?? step.kind}</span>
          <span className="step-name">{step.name}</span>
          <span className="step-duration">
            {step.duration_ms !== null ? `${step.duration_ms} ms` : ""}
          </span>
          {step.error ? <span className="step-err">{step.error}</span> : null}
          <details className="step-attrs">
            <summary>参数 / 结果</summary>
            <pre>{JSON.stringify(step.attributes, null, 2)}</pre>
          </details>
        </li>
      ))}
    </ol>
  );
}

export function PlaygroundPage() {
  const agents = useApi<{ default: string; agents: PlaygroundAgent[] }>("/playground/agents");
  const [session, setSession] = useState<PlaygroundSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [steps, setSteps] = useState<PlaygroundStep[]>([]);
  const [world, setWorld] = useState<WorldState | null>(null);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [agentKey, setAgentKey] = useState("fix-3-completion");
  const booted = useRef(false);
  const listRef = useRef<HTMLDivElement>(null);

  const createSession = async (key: string) => {
    setError(null);
    setSending(false);
    try {
      const created = await postJSON<PlaygroundSession>("/playground/sessions", { agent: key });
      setSession(created);
      setMessages([]);
      setSteps([]);
      setWorld(created.world_state);
      setAgentKey(key);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    if (booted.current || !agents.data) return;
    booted.current = true;
    void createSession(agents.data.default);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agents.data]);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, sending]);

  const send = async (text: string) => {
    const message = text.trim();
    if (!message || sending) return;
    if (!session) {
      setError("会话尚未创建，请点“新会话”。");
      return;
    }
    setInput("");
    setSending(true);
    setError(null);
    setMessages((prev) => [...prev, { role: "user", content: message }]);
    try {
      const turn = await postJSON<PlaygroundTurn>(
        `/playground/sessions/${session.session_id}/messages`,
        { message },
      );
      setMessages(turn.messages);
      setSteps(turn.steps);
      setWorld(turn.world_state);
      setSession((prev) => (prev ? { ...prev, turns: turn.turn } : prev));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSending(false);
    }
  };

  const reset = async () => {
    if (session) {
      await deleteJSON(`/playground/sessions/${session.session_id}`).catch(() => undefined);
    }
    await createSession(agentKey);
  };

  return (
    <div className="page playground">
      <div className="page-head">
        <div>
          <h1>Playground</h1>
          <p className="sub">
            直接和客服 Agent 对话：它会真实调用工具、改业务库；右侧是执行轨迹与最终世界状态。
          </p>
        </div>
        <div className="head-actions">
          <select
            className="select"
            value={agentKey}
            onChange={(event) => void createSession(event.target.value)}
            aria-label="选择 Agent 版本"
          >
            {(agents.data?.agents ?? []).map((agent) => (
              <option key={agent.key} value={agent.key}>
                {agent.label}
              </option>
            ))}
          </select>
          <button type="button" className="btn" onClick={() => void reset()}>
            新会话
          </button>
        </div>
      </div>

      {agents.error ? <p className="state-error">{agents.error}</p> : null}
      {error ? (
        <div className="state state-error" role="alert">
          <strong>请求失败</strong>
          <p>{error}</p>
        </div>
      ) : null}

      <div className="playground-grid">
        <section className="panel chat-panel">
          <div className="chat-head">
            <span className={`health ${session ? "health-ok" : "health-bad"}`}>
              <span className="dot" aria-hidden="true" />
              {session ? `${session.agent_label} · 第 ${session.turns} 轮` : "连接中"}
            </span>
            <span className="hint">只读前端 · 后端写入独立 playground.db</span>
          </div>

          <div className="chat-list" ref={listRef}>
            {messages.length === 0 ? (
              <div className="chat-empty">
                <p>输入一条客服诉求，或者点下面的示例开始：</p>
                <div className="quick-prompts">
                  {QUICK_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      className="quick-prompt"
                      onClick={() => void send(prompt)}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((message, index) => (
                <div key={index} className={`chat-msg chat-${message.role}`}>
                  <div className="chat-role">{message.role === "user" ? "用户" : "Agent"}</div>
                  <div className="chat-bubble">{message.content}</div>
                </div>
              ))
            )}
            {sending ? (
              <div className="chat-msg chat-assistant">
                <div className="chat-role">Agent</div>
                <div className="chat-bubble chat-thinking">
                  <span className="spinner" aria-hidden="true" /> 正在调用工具…
                </div>
              </div>
            ) : null}
          </div>

          <div className="composer">
            <textarea
              className="chat-input"
              rows={2}
              placeholder="例如：客户 C1003 的订单 O3003 要退款，按政策处理并回复客户。"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(input);
                }
              }}
              disabled={sending}
            />
            <button
              type="button"
              className="btn btn-primary send-btn"
              onClick={() => void send(input)}
              disabled={sending || !input.trim()}
            >
              {sending ? "执行中…" : "发送"}
            </button>
          </div>
        </section>

        <aside className="playground-side">
          <section className="panel">
            <div className="panel-head">
              <h2>执行轨迹</h2>
              <span className="hint">{steps.length} 步</span>
            </div>
            <StepList steps={steps} />
          </section>
          <section className="panel">
            <div className="panel-head">
              <h2>世界状态</h2>
              <span className="hint">任务结束后快照</span>
            </div>
            <WorldSummary world={world} />
          </section>
        </aside>
      </div>
    </div>
  );
}

"""Interactive playground: chat with the ReAct agent against a live sandbox.

The evaluation API stays read-only over ``data/eval.db``. This module owns a
separate database (``data/playground.db``), a separate cassette directory and
throw-away sandbox directories, so a human poking at the agent can never mutate
evaluation evidence.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field

from agent import registry
from agent.react import ReActAgent
from evalharness.db import Store
from evalharness.llm import build_client
from evalharness.sdk import Tracer
from sandbox.demo import demo_setup
from sandbox.env import Sandbox

MAX_MESSAGE_CHARS = 2000
MAX_SESSIONS = 20
MAX_STEPS = 40

AGENT_LABELS = {
    "fix-3-completion": "修复版（校验 + 控制流 + 完成度）",
    "baseline": "原始版（故意不健壮）",
}

AGENT_DESCRIPTIONS = {
    "fix-3-completion": "会校验退款政策、阻断循环、退款后补通知；适合正常演示。",
    "baseline": "不做参数校验、不检测循环、不检查完成度；适合演示失败与归因。",
}


class SessionCreate(BaseModel):
    agent: str = "fix-3-completion"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


@dataclass
class PlaygroundSession:
    id: str
    agent: str
    directory: Path
    sandbox: Sandbox
    messages: list[dict[str, str]] = field(default_factory=list)
    turns: int = 0
    created_at: float = field(default_factory=time.time)
    lock: threading.Lock = field(default_factory=threading.Lock)


class PlaygroundService:
    def __init__(self, root: Path, state_dir: str | Path | None = None):
        self.root = Path(root)
        self.state_dir = Path(state_dir) if state_dir else self.root / "data"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.playground_dir = self.state_dir / "playground"
        self.playground_dir.mkdir(parents=True, exist_ok=True)

        self.store = Store(self.state_dir / "playground.db")
        self.run_id = self._ensure_run()
        self.client = build_client(
            backend="mock",
            cassette_dir=str(self.state_dir / "playground_cassettes"),
            mode="auto",
        )
        self._sessions: dict[str, PlaygroundSession] = {}
        self._lock = threading.RLock()

    # ------------------------------------------------------------- lifecycle
    def _ensure_run(self) -> str:
        for run in self.store.list_runs(50):
            if run["agent_version"] == "playground":
                return run["id"]
        return self.store.create_run(
            dataset_version="playground",
            agent_version="playground",
            model="mock-support-model",
            config_hash="playground",
            meta={"kind": "interactive"},
        )

    def close(self) -> None:
        with self._lock:
            for session in list(self._sessions.values()):
                session.sandbox.close()
                shutil.rmtree(session.directory, ignore_errors=True)
            self._sessions.clear()
        self.store.close()

    # -------------------------------------------------------------- sessions
    def create_session(self, agent_key: str) -> dict[str, Any]:
        if agent_key not in registry.VARIANTS:
            raise HTTPException(status_code=400, detail=f"未知 Agent 版本：{agent_key}")
        with self._lock:
            self._evict_if_needed()
            session_id = "s_" + uuid.uuid4().hex[:12]
            directory = self.playground_dir / session_id
            directory.mkdir(parents=True, exist_ok=True)
            sandbox = Sandbox.create(directory, demo_setup())
            session = PlaygroundSession(
                id=session_id, agent=agent_key, directory=directory, sandbox=sandbox
            )
            self._sessions[session_id] = session
            return self._session_payload(session)

    def get_session(self, session_id: str) -> dict[str, Any]:
        session = self._require(session_id)
        with session.lock:
            return self._session_payload(session)

    def delete_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is None:
            raise HTTPException(status_code=404, detail=f"会话不存在：{session_id}")
        with session.lock:
            session.sandbox.close()
            shutil.rmtree(session.directory, ignore_errors=True)
        return {"ok": True, "session_id": session_id}

    def chat(self, session_id: str, message: str) -> dict[str, Any]:
        session = self._require(session_id)
        message = message.strip()
        if not message:
            raise HTTPException(status_code=422, detail="消息不能为空")
        with session.lock:
            sandbox = session.sandbox
            trace, answer, steps = self._run_turn(session, message)
            world = sandbox.snapshot()
            session.messages.append({"role": "user", "content": message})
            session.messages.append({"role": "assistant", "content": answer})
            session.turns += 1
            return {
                "session_id": session.id,
                "agent": session.agent,
                "turn": session.turns,
                "answer": answer,
                "steps": steps,
                "world_state": world,
                "messages": session.messages,
                "trace_id": trace.id,
            }

    # ------------------------------------------------------------------- run
    def _run_turn(
        self, session: PlaygroundSession, message: str
    ) -> tuple[Any, str, list[dict[str, Any]]]:
        tracer = Tracer(self.store, self.run_id)
        trace = tracer.start_trace(f"{session.id}_turn_{session.turns + 1}")
        agent = ReActAgent(self.client, registry.get(session.agent))
        try:
            result = agent.run(
                {"goal": self._goal_with_context(session, message)}, session.sandbox, tracer
            )
            world = session.sandbox.snapshot()
            tracer.end_trace(
                trace,
                final_output=result.final_output,
                world_state=world,
                status="pass",
            )
            spans = self.store.spans_for_trace(trace.id)
            return trace, result.final_output, _steps(spans)
        except Exception as exc:  # noqa: BLE001 - surface to the UI, keep server alive
            tracer.end_trace(
                trace,
                final_output="",
                world_state={},
                status="error",
                error=f"{type(exc).__name__}: {exc}",
            )
            raise HTTPException(status_code=500, detail=f"Agent 执行失败：{exc}") from exc

    def _goal_with_context(self, session: PlaygroundSession, message: str) -> str:
        pairs = []
        messages = session.messages[-4:]
        for index in range(0, len(messages) - 1, 2):
            user = messages[index]
            assistant = messages[index + 1]
            if user["role"] == "user" and assistant["role"] == "assistant":
                pairs.append(f"用户：{user['content']}\n客服：{assistant['content']}")
        if not pairs:
            return message
        # Current request first: the model anchors on the ids mentioned here.
        return f"{message}\n\n[此前对话，仅作参考]\n" + "\n".join(pairs)

    # --------------------------------------------------------------- helpers
    def _require(self, session_id: str) -> PlaygroundSession:
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"会话不存在：{session_id}")
        return session

    def _evict_if_needed(self) -> None:
        if len(self._sessions) < MAX_SESSIONS:
            return
        oldest = min(self._sessions.values(), key=lambda item: item.created_at)
        self._sessions.pop(oldest.id, None)
        oldest.sandbox.close()
        shutil.rmtree(oldest.directory, ignore_errors=True)

    def _session_payload(self, session: PlaygroundSession) -> dict[str, Any]:
        return {
            "session_id": session.id,
            "agent": session.agent,
            "agent_label": AGENT_LABELS.get(session.agent, session.agent),
            "messages": session.messages,
            "turns": session.turns,
            "world_state": session.sandbox.snapshot(),
        }


def _steps(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for span in spans[:MAX_STEPS]:
        attrs = span.get("attributes") or {}
        steps.append(
            {
                "id": span["id"],
                "kind": span["kind"],
                "name": span["name"],
                "status": span["status"],
                "error": span["error"],
                "started_at": span["started_at"],
                "duration_ms": attrs.get("duration_ms"),
                "attributes": _trim_attributes(attrs),
            }
        )
    return steps


def _trim_attributes(attrs: dict[str, Any]) -> dict[str, Any]:
    trimmed: dict[str, Any] = {}
    for key, value in attrs.items():
        if key == "result" and isinstance(value, dict):
            trimmed[key] = _shrink(value)
        elif isinstance(value, (str, int, float, bool)) or value is None:
            trimmed[key] = value[:400] if isinstance(value, str) else value
        else:
            trimmed[key] = _shrink(value)
    return trimmed


def _shrink(value: Any, limit: int = 600) -> Any:
    try:
        text = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)[:limit]
    if len(text) <= limit:
        return value
    return text[:limit] + "…"

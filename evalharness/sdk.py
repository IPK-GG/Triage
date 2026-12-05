"""Tracing SDK: Trace + nested spans, persisted as they happen.

    tracer = Tracer(store, run_id)
    trace = tracer.start_trace("t_001")
    with tracer.span("llm", "chat", model="mock"):
        ...
    tracer.end_trace(trace, final_output="...", world_state={...}, status="pass")

Spans form a tree via parent_id; that tree is the physical shape of a
trajectory and the only input the attribution rules need.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

from .db import Store
from .util import new_id, now_iso


@dataclass
class Span:
    id: str
    trace_id: str
    parent_id: str | None
    kind: str
    name: str
    started_at: str
    started_mono: float
    attributes: dict[str, Any] = field(default_factory=dict)
    status: str = "ok"
    error: str | None = None

    def set(self, **attrs: Any) -> None:
        """Merge attributes; values stay JSON-serialisable."""
        self.attributes.update(attrs)

    def fail(self, error: str, **attrs: Any) -> None:
        self.status = "error"
        self.error = error
        self.attributes.update(attrs)


@dataclass
class Trace:
    id: str
    run_id: str
    case_id: str
    started_at: str
    started_mono: float
    spans: list[Span] = field(default_factory=list)
    in_tokens: int = 0
    out_tokens: int = 0
    cost_usd: float = 0.0
    steps: int = 0


class Tracer:
    def __init__(self, store: Store, run_id: str):
        self.store = store
        self.run_id = run_id
        self._trace: Trace | None = None
        self._stack: list[Span] = []

    # ------------------------------------------------------------------ trace
    def start_trace(self, case_id: str) -> Trace:
        trace_id = self.store.insert_trace(run_id=self.run_id, case_id=case_id)
        self._trace = Trace(
            id=trace_id,
            run_id=self.run_id,
            case_id=case_id,
            started_at=now_iso(),
            started_mono=time.perf_counter(),
        )
        self._stack = []
        return self._trace

    @property
    def trace(self) -> Trace:
        if self._trace is None:
            raise RuntimeError("start_trace() must be called first")
        return self._trace

    # ------------------------------------------------------------------- span
    @contextmanager
    def span(self, kind: str, name: str, **attrs: Any) -> Iterator[Span]:
        trace = self.trace
        parent = self._stack[-1].id if self._stack else None
        span = Span(
            id=new_id("sp"),
            trace_id=trace.id,
            parent_id=parent,
            kind=kind,
            name=name,
            started_at=now_iso(),
            started_mono=time.perf_counter(),
            attributes=dict(attrs),
        )
        # Insert on entry so a crash mid-span still leaves evidence.
        span.id = self.store.insert_span(
            trace_id=trace.id,
            parent_id=parent,
            kind=kind,
            name=name,
            started_at=span.started_at,
            attributes=span.attributes,
        )
        trace.spans.append(span)
        self._stack.append(span)
        try:
            yield span
        except Exception as exc:  # noqa: BLE001 - recorded, then re-raised
            span.fail(f"{type(exc).__name__}: {exc}")
            raise
        finally:
            self._stack.pop()
            ended_at = now_iso()
            duration_ms = int((time.perf_counter() - span.started_mono) * 1000)
            attrs_out = dict(span.attributes)
            attrs_out.setdefault("duration_ms", duration_ms)
            self.store.update_span(
                span.id,
                ended_at=ended_at,
                attributes=attrs_out,
                status=span.status,
                error=span.error,
            )
            self._account(span, attrs_out)

    def _account(self, span: Span, attrs: dict[str, Any]) -> None:
        trace = self.trace
        if span.kind == "llm":
            trace.steps += 1
            trace.in_tokens += int(attrs.get("in_tokens", 0) or 0)
            trace.out_tokens += int(attrs.get("out_tokens", 0) or 0)
            trace.cost_usd += float(attrs.get("cost_usd", 0.0) or 0.0)

    # ------------------------------------------------------------------- end
    def end_trace(
        self,
        trace: Trace,
        *,
        final_output: str = "",
        world_state: dict[str, Any] | None = None,
        status: str,
        error: str | None = None,
    ) -> None:
        latency_ms = int((time.perf_counter() - trace.started_mono) * 1000)
        self.store.update_trace(
            trace.id,
            status=status,
            steps=trace.steps,
            in_tokens=trace.in_tokens,
            out_tokens=trace.out_tokens,
            cost_usd=round(trace.cost_usd, 8),
            latency_ms=latency_ms,
            final_output=final_output,
            world_state=_jsonable(world_state or {}),
        )
        if error:
            self.store.insert_span(
                trace_id=trace.id,
                parent_id=None,
                kind="final",
                name="trace_error",
                started_at=now_iso(),
                attributes={"error": error},
                status="error",
                error=error,
            )


def _jsonable(obj: Any) -> Any:
    import json

    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))

"""Triage Web Console — read-only FastAPI view over ``data/eval.db``.

Business logic is not re-implemented here; it is imported from the frozen
evaluation chain:

* ``evalharness.report.compute_metrics``      -> run metrics
* ``evalharness.attribution.summarize_run``   -> per-run failure attribution
* ``evalharness.attribution.classify``        -> single-trace attribution
* ``evalharness.dataset.load``                -> cases / families

``ReadStore`` is a thin adapter exposing the five ``Store`` read methods those
functions depend on, backed by a SQLite connection opened with ``mode=ro``.
No INSERT / UPDATE / DELETE / DDL is ever executed.

Run with (from the repository root)::

    python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import html
import json
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from agent.registry import KEY_BY_NAME
from evalharness import attribution
from evalharness import dataset as dataset_module
from evalharness.db import read_json_text
from evalharness.report import Metrics, compute_metrics
from evalharness.stats import paired_bootstrap, wilson_interval
from server.playground import (
    AGENT_DESCRIPTIONS,
    AGENT_LABELS,
    ChatRequest,
    PlaygroundService,
    SessionCreate,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "eval.db"
DEFAULT_REPORTS_DIR = ROOT / "reports"
DEFAULT_DATASET_DIR = ROOT / "dataset"
DEFAULT_DIST_DIR = ROOT / "web" / "dist"

CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
TRACE_STATUSES = {"pass", "fail", "error"}
RUN_ID_RE = re.compile(r"^run_[0-9a-f]{16}$")
PLAYGROUND_ENABLED = os.environ.get("TRIAGE_ENABLE_PLAYGROUND", "1").strip().lower() not in {
    "0",
    "false",
    "no",
}


# --------------------------------------------------------------------------- #
# Read-only store
# --------------------------------------------------------------------------- #
def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """sqlite3.Row -> dict, decoding the JSON columns like evalharness.db does."""
    if row is None:
        return None
    data = dict(row)
    for key in ("attributes", "meta", "world_state"):
        if key in data and isinstance(data[key], str):
            data[key] = read_json_text(data[key])
    return data


class ReadStore:
    """Minimal read-only adapter: the five methods the harness aggregators use."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        uri = "file:" + quote(self.path.resolve().as_posix(), safe="/:") + "?mode=ro"
        self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

    # ------------------------------------------------------------- lifecycle
    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "ReadStore":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ runs
    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return _row_to_dict(row)

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT r.*, "
            " (SELECT COUNT(*) FROM traces t WHERE t.run_id=r.id) AS n_traces, "
            " (SELECT COUNT(*) FROM traces t WHERE t.run_id=r.id AND t.status='pass') AS n_pass, "
            " (SELECT COUNT(*) FROM traces t WHERE t.run_id=r.id AND t.status='fail') AS n_fail "
            "FROM runs r ORDER BY r.created_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]

    def count_runs(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0])

    # ---------------------------------------------------------------- traces
    def get_trace(self, trace_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM traces WHERE id=?", (trace_id,)).fetchone()
        return _row_to_dict(row)

    def traces_for_run(self, run_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM traces WHERE run_id=? ORDER BY case_id", (run_id,)
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]

    # ----------------------------------------------------------------- spans
    def spans_for_run(self, run_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT s.* FROM spans s JOIN traces t ON t.id=s.trace_id "
            "WHERE t.run_id=? ORDER BY s.started_at, s.rowid",
            (run_id,),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]

    def spans_for_trace(self, trace_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM spans WHERE trace_id=? ORDER BY started_at, rowid", (trace_id,)
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]

    # ---------------------------------------------------------------- scores
    def scores_for_run(self, run_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT s.* FROM scores s JOIN traces t ON t.id=s.trace_id WHERE t.run_id=?",
            (run_id,),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]

    def scores_for_trace(self, trace_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM scores WHERE trace_id=?", (trace_id,)
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]


# --------------------------------------------------------------------------- #
# Serialisation helpers
# --------------------------------------------------------------------------- #
def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def _agent_key(agent_version: str) -> str:
    return KEY_BY_NAME.get(agent_version, agent_version)


def _round_floats(value: Any, digits: int = 3) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, dict):
        return {k: _round_floats(v, digits) for k, v in value.items()}
    if isinstance(value, list):
        return [_round_floats(v, digits) for v in value]
    return value


def _run_item(row: dict[str, Any]) -> dict[str, Any]:
    n_pass = int(row.get("n_pass") or 0)
    n_fail = int(row.get("n_fail") or 0)
    scored = n_pass + n_fail
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "agent_version": row["agent_version"],
        "agent_key": _agent_key(row["agent_version"]),
        "dataset_version": row["dataset_version"],
        "model": row["model"],
        "status": row["status"],
        "n_traces": int(row.get("n_traces") or 0),
        "n_pass": n_pass,
        "pass_rate": round(n_pass / scored, 3) if scored else 0.0,
        "config_hash": row["config_hash"],
        "git_sha": row["git_sha"],
    }


def _metric_payload(metrics: Metrics) -> dict[str, Any]:
    """Contract 5.3 keys, rounded like the examples in the contract."""
    ci_low, ci_high = wilson_interval(metrics.n_pass, metrics.n_pass + metrics.n_fail)
    return {
        "n": metrics.n,
        "n_pass": metrics.n_pass,
        "n_fail": metrics.n_fail,
        "n_error": metrics.n_error,
        "pass_rate": round(metrics.pass_rate, 3),
        "pass_rate_ci": [round(ci_low, 4), round(ci_high, 4)],
        "avg_steps": round(metrics.avg_steps, 2),
        "tokens_per_task": round(metrics.tokens_per_task),
        "cost_per_task": round(metrics.cost_per_task, 6),
        "total_cost": round(metrics.total_cost, 6),
        "p50_latency_ms": round(metrics.p50_latency),
        "p95_latency_ms": round(metrics.p95_latency),
        "tool_error_rate": round(metrics.tool_error_rate, 3),
    }


def _preview(text: Any, limit: int = 160) -> str:
    if text is None:
        return ""
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _parse_iso(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _duration_ms(started_at: Any, ended_at: Any) -> int | None:
    start, end = _parse_iso(started_at), _parse_iso(ended_at)
    if start is None or end is None:
        return None
    return int(round((end - start).total_seconds() * 1000))


def _case_payload(case: Any) -> dict[str, Any] | None:
    if case is None:
        return None
    return {
        "id": case.id,
        "goal": case.goal,
        "family": case.family,
        "difficulty": case.difficulty,
        "gold_steps": list(case.gold_steps),
        "must_contain": list(case.must_contain),
        "must_not_contain": list(case.must_not_contain),
    }


def _trace_item(trace: dict[str, Any], cases: dict[str, Any]) -> dict[str, Any]:
    case = cases.get(trace["case_id"])
    return {
        "id": trace["id"],
        "case_id": trace["case_id"],
        "family": case.family if case is not None else None,
        "status": trace["status"],
        "steps": int(trace.get("steps") or 0),
        "in_tokens": int(trace.get("in_tokens") or 0),
        "out_tokens": int(trace.get("out_tokens") or 0),
        "cost_usd": float(trace.get("cost_usd") or 0.0),
        "latency_ms": int(trace.get("latency_ms") or 0),
        "final_output_preview": _preview(trace.get("final_output")),
    }


def _score_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "scorer": row["scorer"],
        "value": float(row["value"]),
        "rationale": row["rationale"],
        "judge_model": row["judge_model"],
    }


def _span_tree(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assemble the span tree by parent_id, preserving start-time order."""
    nodes: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for span in spans:
        attrs = span.get("attributes")
        node = {
            "id": span["id"],
            "parent_id": span["parent_id"],
            "kind": span["kind"],
            "name": span["name"],
            "started_at": span["started_at"],
            "ended_at": span["ended_at"],
            "status": span["status"],
            "error": span["error"],
            "duration_ms": _duration_ms(span["started_at"], span["ended_at"]),
            "attributes": attrs if isinstance(attrs, dict) else {},
            "children": [],
        }
        nodes[node["id"]] = node
        ordered.append(node)

    roots: list[dict[str, Any]] = []
    for node in ordered:
        parent_id = node["parent_id"]
        parent = nodes.get(parent_id) if parent_id else None
        if parent is None:
            roots.append(node)
        else:
            parent["children"].append(node)
    return roots


def _family_summary(traces: list[dict[str, Any]], dataset: Any) -> list[dict[str, Any]]:
    cases = {c.id: c for c in dataset.cases} if dataset is not None else {}
    buckets: dict[str, dict[str, Any]] = {}
    for trace in traces:
        case = cases.get(trace["case_id"])
        if case is None:
            continue
        bucket = buckets.setdefault(case.family, {"family": case.family, "n": 0, "pass": 0})
        bucket["n"] += 1
        if trace["status"] == "pass":
            bucket["pass"] += 1
    out: list[dict[str, Any]] = []
    for family in sorted(buckets):
        bucket = buckets[family]
        out.append(
            {
                "family": bucket["family"],
                "n": bucket["n"],
                "pass": bucket["pass"],
                "pass_rate": round(bucket["pass"] / bucket["n"], 3) if bucket["n"] else 0.0,
            }
        )
    return out


def _attribution_counts(store: ReadStore, dataset: Any, run_id: str) -> dict[str, int]:
    if dataset is None:
        return {}
    summary = attribution.summarize_run(store, dataset, run_id)
    return {category: int(count) for category, count in summary["counts"].items()}


def _attribution_payload(store: ReadStore, dataset: Any, run_id: str) -> dict[str, Any]:
    counts = _attribution_counts(store, dataset, run_id)
    return {"total": int(sum(counts.values())), "counts": counts}


def _trace_attribution(trace: dict[str, Any], case: Any, spans: list[dict[str, Any]]) -> dict[str, Any]:
    status = trace["status"]
    if status == "pass":
        return {"category": "none", "evidence": "通过"}
    if status == "error":
        return {"category": "error", "evidence": "执行异常"}
    if case is None:
        return {"category": "unknown", "evidence": "数据集中缺少该用例，无法归因"}
    result = attribution.classify(case, spans, trace.get("world_state") or {})
    payload: dict[str, Any] = {"category": result.category, "evidence": result.evidence}
    if result.details:
        payload["details"] = result.details
    return payload


# --------------------------------------------------------------------------- #
# Filesystem-backed auxiliary data
# --------------------------------------------------------------------------- #
_DATASET_CACHE: dict[tuple[str, int, int], Any] = {}


def _load_dataset(path: Path) -> Any:
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key not in _DATASET_CACHE:
        _DATASET_CACHE[key] = dataset_module.load(path)
    return _DATASET_CACHE[key]


def _dataset_for_version(version: Any, dataset_dir: Path) -> Any:
    stem = str(version or "").split("@", 1)[0].strip()
    candidates: list[Path] = []
    if stem:
        candidates.append(dataset_dir / f"{stem}.jsonl")
    candidates.append(dataset_dir / "v1.jsonl")
    for path in candidates:
        dataset = _load_dataset(path)
        if dataset is not None:
            return dataset
    return None


def _load_calibration(run_id: str, reports_dir: Path) -> dict[str, Any] | None:
    path = reports_dir / f"calibration_{run_id}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"judge 校准文件不可读：{_display_path(path)}（{exc}）") from exc
    return _round_floats(data)


def _load_report(run_id: str, reports_dir: Path) -> str | None:
    # Defense in depth: run ids are generated, never user-controlled paths.
    if not RUN_ID_RE.fullmatch(run_id):
        return None
    path = reports_dir / f"{run_id}.md"
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"报告文件不可读：{_display_path(path)}（{exc}）") from exc


def _build_hint_html(db_display: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Triage · 前端未构建</title>
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: #0b0f14; color: #e5e7eb;
         font-family: "Inter", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif; }}
  main {{ max-width: 680px; padding: 40px; background: #121821;
         border: 1px solid #1f2937; border-radius: 10px; }}
  h1 {{ margin: 0 0 8px; font-size: 22px; }}
  .badge {{ display: inline-block; margin: 0 0 24px; padding: 2px 8px;
           border-radius: 6px; font-size: 12px; color: #f59e0b; border: 1px solid #f59e0b; }}
  p, li {{ color: #94a3b8; line-height: 1.7; font-size: 14px; }}
  code {{ font-family: "JetBrains Mono", "Cascadia Code", ui-monospace, monospace;
          color: #38bdf8; background: #0f141b; padding: 1px 5px; border-radius: 4px; }}
  a {{ color: #38bdf8; }}
  .muted {{ font-size: 12px; }}
</style>
</head>
<body>
<main>
  <h1>Triage Web Console</h1>
  <p class="badge">后端在线 · 前端尚未构建</p>
  <p>没有找到 <code>web/dist/index.html</code>，因此这个地址暂时不提供页面，只提供 API。</p>
  <ol>
    <li><code>cd web</code></li>
    <li><code>npm install --ignore-scripts</code></li>
    <li><code>npm run build</code></li>
    <li>重启后端：<code>python -m uvicorn server.app:app --host 127.0.0.1 --port 8000</code></li>
  </ol>
  <p>API：<a href="/api/health">/api/health</a> · <a href="/api/runs">/api/runs</a> · <a href="/docs">/docs</a></p>
  <p class="muted">数据库：<code>{html.escape(db_display)}</code></p>
</main>
</body>
</html>
"""


# --------------------------------------------------------------------------- #
# App factory
# --------------------------------------------------------------------------- #
def _resolve_path(value: str | Path | None, default: Path) -> Path:
    path = Path(value) if value else default
    if not path.is_absolute():
        path = ROOT / path
    return path


def create_app(
    *,
    db_path: str | Path | None = None,
    reports_dir: str | Path | None = None,
    dataset_dir: str | Path | None = None,
    dist_dir: str | Path | None = None,
) -> FastAPI:
    db = _resolve_path(db_path or os.environ.get("TRIAGE_DB"), DEFAULT_DB_PATH)
    reports = _resolve_path(reports_dir, DEFAULT_REPORTS_DIR)
    datasets = _resolve_path(dataset_dir, DEFAULT_DATASET_DIR)
    dist = _resolve_path(dist_dir, DEFAULT_DIST_DIR)
    dist_root = dist.resolve()
    db_display = _display_path(db)

    app = FastAPI(
        title="Triage Web Console API",
        description="Read-only view over the eval-harness SQLite database.",
        version="0.2.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "HEAD", "OPTIONS"],
        allow_headers=["*"],
    )

    playground = PlaygroundService(ROOT, os.environ.get("TRIAGE_STATE_DIR"))
    app.state.playground = playground

    @app.exception_handler(sqlite3.Error)
    async def _sqlite_error_handler(_request: Any, exc: sqlite3.Error) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": f"数据库不可读：{exc}"})

    def open_store() -> ReadStore:
        if not db.is_file():
            raise HTTPException(
                status_code=503,
                detail=f"数据库不存在：{db_display}（请先运行 python -m evalharness run 生成评测数据）",
            )
        try:
            return ReadStore(db)
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"数据库无法只读打开：{db_display}（{exc}）") from exc

    def dataset_for(store: ReadStore, run_id: str) -> Any:
        run = store.get_run(run_id)
        if run is None:
            return None
        try:
            return _dataset_for_version(run.get("dataset_version"), datasets)
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=503,
                detail=f"数据集不可读：{_display_path(datasets)}（{exc}）",
            ) from exc

    # ------------------------------------------------------------- playground
    def require_playground() -> None:
        if not PLAYGROUND_ENABLED:
            raise HTTPException(status_code=404, detail="Playground 在当前环境未启用")

    @app.get("/api/playground/agents")
    def playground_agents() -> dict[str, Any]:
        require_playground()
        return {
            "default": "fix-3-completion",
            "agents": [
                {
                    "key": key,
                    "label": label,
                    "description": AGENT_DESCRIPTIONS.get(key, ""),
                }
                for key, label in AGENT_LABELS.items()
            ],
        }

    @app.post("/api/playground/sessions")
    def playground_create_session(payload: SessionCreate) -> dict[str, Any]:
        require_playground()
        return playground.create_session(payload.agent)

    @app.get("/api/playground/sessions/{session_id}")
    def playground_get_session(session_id: str) -> dict[str, Any]:
        require_playground()
        return playground.get_session(session_id)

    @app.post("/api/playground/sessions/{session_id}/messages")
    def playground_chat(session_id: str, payload: ChatRequest) -> dict[str, Any]:
        require_playground()
        return playground.chat(session_id, payload.message)

    @app.delete("/api/playground/sessions/{session_id}")
    def playground_delete_session(session_id: str) -> dict[str, Any]:
        require_playground()
        return playground.delete_session(session_id)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        if not db.is_file():
            raise HTTPException(
                status_code=503,
                detail=f"数据库不存在：{db_display}（请先运行 python -m evalharness run 生成评测数据）",
            )
        try:
            with ReadStore(db) as store:
                runs = store.count_runs()
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"数据库不可读：{db_display}（{exc}）") from exc
        return {"status": "ok", "db": db_display, "runs": runs, "playground": PLAYGROUND_ENABLED}

    @app.get("/api/runs")
    def list_runs(limit: int = Query(50, ge=1, le=1000)) -> dict[str, Any]:
        with open_store() as store:
            return {"runs": [_run_item(row) for row in store.list_runs(limit)]}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        with open_store() as store:
            run = store.get_run(run_id)
            if run is None:
                raise HTTPException(status_code=404, detail=f"未找到 run：{run_id}")
            traces = store.traces_for_run(run_id)
            try:
                metrics = compute_metrics(store, run_id)
            except KeyError as exc:  # defensive: row vanished between queries
                raise HTTPException(status_code=404, detail=f"未找到 run：{run_id}") from exc
            dataset = dataset_for(store, run_id)
            n_pass = sum(1 for t in traces if t["status"] == "pass")
            n_fail = sum(1 for t in traces if t["status"] == "fail")
            run_item = _run_item(
                {**run, "n_traces": len(traces), "n_pass": n_pass, "n_fail": n_fail}
            )
            return {
                "run": run_item,
                "metrics": _metric_payload(metrics),
                "families": _family_summary(traces, dataset),
                "attribution": _attribution_payload(store, dataset, run_id),
                "judge": _load_calibration(run_id, reports),
            }

    @app.get("/api/runs/{run_id}/traces")
    def list_traces(
        run_id: str,
        status: str | None = None,
        family: str | None = None,
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ) -> dict[str, Any]:
        if status is not None and status not in TRACE_STATUSES:
            raise HTTPException(status_code=400, detail="status 只能是 pass、fail 或 error")
        with open_store() as store:
            if store.get_run(run_id) is None:
                raise HTTPException(status_code=404, detail=f"未找到 run：{run_id}")
            dataset = dataset_for(store, run_id)
            cases = {c.id: c for c in dataset.cases} if dataset is not None else {}
            traces = store.traces_for_run(run_id)
            if status is not None:
                traces = [t for t in traces if t["status"] == status]
            if family is not None:
                traces = [
                    t
                    for t in traces
                    if cases.get(t["case_id"]) is not None
                    and cases[t["case_id"]].family == family
                ]
            total = len(traces)
            page = traces[offset : offset + limit]
            return {"total": total, "traces": [_trace_item(t, cases) for t in page]}

    @app.get("/api/traces/{trace_id}")
    def get_trace(trace_id: str) -> dict[str, Any]:
        with open_store() as store:
            trace = store.get_trace(trace_id)
            if trace is None:
                raise HTTPException(status_code=404, detail=f"未找到 trace：{trace_id}")
            spans = store.spans_for_trace(trace_id)
            run = store.get_run(trace["run_id"])
            dataset = dataset_for(store, trace["run_id"]) if run is not None else None
            cases = {c.id: c for c in dataset.cases} if dataset is not None else {}
            case = cases.get(trace["case_id"])
            return {
                "trace": trace,
                "case": _case_payload(case),
                "spans": _span_tree(spans),
                "scores": [_score_payload(row) for row in store.scores_for_trace(trace_id)],
                "attribution": _trace_attribution(trace, case, spans),
            }

    @app.get("/api/runs/{run_id}/report")
    def get_report(run_id: str) -> dict[str, Any]:
        with open_store() as store:
            if store.get_run(run_id) is None:
                raise HTTPException(status_code=404, detail=f"未找到 run：{run_id}")
        return {"run_id": run_id, "markdown": _load_report(run_id, reports)}

    @app.get("/api/diff")
    def diff(base: str, head: str) -> dict[str, Any]:
        with open_store() as store:
            base_run = store.get_run(base)
            if base_run is None:
                raise HTTPException(status_code=404, detail=f"未找到 run：{base}")
            head_run = store.get_run(head)
            if head_run is None:
                raise HTTPException(status_code=404, detail=f"未找到 run：{head}")
            try:
                base_metrics = _metric_payload(compute_metrics(store, base))
                head_metrics = _metric_payload(compute_metrics(store, head))
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=f"未找到 run：{exc.args[0]}") from exc
            base_flags = _pass_map(store, base)
            head_flags = _pass_map(store, head)
            common = sorted(set(base_flags) & set(head_flags))
            delta = {
                "pass_rate_pp": round((head_metrics["pass_rate"] - base_metrics["pass_rate"]) * 100, 1),
                "pass_rate_ci": [
                    round(value, 1)
                    for value in paired_bootstrap(
                        [base_flags[case_id] for case_id in common],
                        [head_flags[case_id] for case_id in common],
                    )
                ],
                "avg_steps": round(head_metrics["avg_steps"] - base_metrics["avg_steps"], 2),
                "tokens_per_task": round(
                    head_metrics["tokens_per_task"] - base_metrics["tokens_per_task"]
                ),
                "cost_per_task": round(
                    head_metrics["cost_per_task"] - base_metrics["cost_per_task"], 6
                ),
                "p95_latency_ms": round(head_metrics["p95_latency_ms"] - base_metrics["p95_latency_ms"]),
                "tool_error_rate_pp": round(
                    (head_metrics["tool_error_rate"] - base_metrics["tool_error_rate"]) * 100, 1
                ),
            }

            dataset = dataset_for(store, head) or dataset_for(store, base)
            base_counts = _attribution_counts(store, dataset, base)
            head_counts = _attribution_counts(store, dataset, head)
            return {
                "base": _diff_side(base, base_run, base_metrics),
                "head": _diff_side(head, head_run, head_metrics),
                "delta": delta,
                "families": _diff_families(store, dataset, base, head),
                "attribution": _diff_attribution(base_counts, head_counts),
            }

    # ------------------------------------------------------- static frontend
    index_file = dist_root / "index.html"
    assets_dir = dist_root / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> Any:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if index_file.is_file():
            if full_path:
                candidate = (dist_root / full_path).resolve()
                if candidate.is_file() and candidate.is_relative_to(dist_root):
                    return FileResponse(candidate)
            return FileResponse(index_file)
        return HTMLResponse(_build_hint_html(db_display), status_code=200)

    return app


def _pass_map(store: ReadStore, run_id: str) -> dict[str, int]:
    return {
        trace["case_id"]: 1 if trace["status"] == "pass" else 0
        for trace in store.traces_for_run(run_id)
        if trace["status"] in {"pass", "fail"}
    }


def _diff_side(run_id: str, run: dict[str, Any], metrics: dict[str, Any]) -> dict[str, Any]:    return {
        "id": run_id,
        "agent_version": run["agent_version"],
        "pass_rate": metrics["pass_rate"],
        "avg_steps": metrics["avg_steps"],
        "tokens_per_task": metrics["tokens_per_task"],
        "cost_per_task": metrics["cost_per_task"],
        "p95_latency_ms": metrics["p95_latency_ms"],
        "tool_error_rate": metrics["tool_error_rate"],
    }


def _diff_families(store: ReadStore, dataset: Any, base: str, head: str) -> list[dict[str, Any]]:
    """Per-family pass counts over the dataset cases (same rule as render_diff)."""
    if dataset is None:
        return []
    base_traces = {t["case_id"]: t for t in store.traces_for_run(base)}
    head_traces = {t["case_id"]: t for t in store.traces_for_run(head)}
    buckets: dict[str, dict[str, Any]] = {}
    for case in dataset.cases:
        bucket = buckets.setdefault(
            case.family,
            {"family": case.family, "base_pass": 0, "base_n": 0, "head_pass": 0, "head_n": 0},
        )
        base_trace = base_traces.get(case.id)
        if base_trace is not None:
            bucket["base_n"] += 1
            bucket["base_pass"] += 1 if base_trace["status"] == "pass" else 0
        head_trace = head_traces.get(case.id)
        if head_trace is not None:
            bucket["head_n"] += 1
            bucket["head_pass"] += 1 if head_trace["status"] == "pass" else 0
    families: list[dict[str, Any]] = []
    for name in sorted(buckets):
        bucket = buckets[name]
        bucket["delta"] = bucket["head_pass"] - bucket["base_pass"]
        families.append(bucket)
    return families


def _diff_attribution(
    base_counts: dict[str, int], head_counts: dict[str, int]
) -> dict[str, dict[str, int]]:
    keys = [c for c in attribution.CATEGORIES if c in base_counts or c in head_counts]
    extras = sorted((set(base_counts) | set(head_counts)) - set(attribution.CATEGORIES))
    keys.extend(extras)
    return {
        "base": {key: int(base_counts.get(key, 0)) for key in keys},
        "head": {key: int(head_counts.get(key, 0)) for key in keys},
        "delta": {key: int(head_counts.get(key, 0)) - int(base_counts.get(key, 0)) for key in keys},
    }


app = create_app()

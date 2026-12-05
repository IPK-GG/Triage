"""SQLite storage layer (WAL). One process-wide connection guarded by a lock.

The runner fans cases out over threads; SQLite handles a single writer well, so
all access is serialised here instead of opening a connection per thread and
fighting over busy_timeout. Trace volume is small (thousands of rows), so this
is not a bottleneck and it keeps the write path deterministic.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

from .util import new_id, now_iso, read_json, stable_json_dumps

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=30.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(_SCHEMA_PATH.read_text(encoding="utf-8"))
        self._conn.commit()

    # ---------------------------------------------------------------- lifecycle
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------- runs
    def create_run(
        self,
        *,
        dataset_version: str,
        agent_version: str,
        model: str,
        config_hash: str,
        git_sha: str | None = None,
        status: str = "running",
        meta: dict[str, Any] | None = None,
    ) -> str:
        run_id = new_id("run")
        with self._lock:
            self._conn.execute(
                "INSERT INTO runs (id, created_at, dataset_version, agent_version, model, "
                "config_hash, git_sha, status, meta) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    now_iso(),
                    dataset_version,
                    agent_version,
                    model,
                    config_hash,
                    git_sha,
                    status,
                    stable_json_dumps(meta or {}),
                ),
            )
            self._conn.commit()
        return run_id

    def finish_run(self, run_id: str, status: str, meta: dict[str, Any] | None = None) -> None:
        with self._lock:
            if meta is None:
                self._conn.execute("UPDATE runs SET status=? WHERE id=?", (status, run_id))
            else:
                row = self._conn.execute("SELECT meta FROM runs WHERE id=?", (run_id,)).fetchone()
                merged = json.loads(row["meta"] or "{}") if row else {}
                merged.update(meta)
                self._conn.execute(
                    "UPDATE runs SET status=?, meta=? WHERE id=?",
                    (status, stable_json_dumps(merged), run_id),
                )
            self._conn.commit()

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._query_one("SELECT * FROM runs WHERE id=?", (run_id,))
        return _row_to_dict(row)

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT r.*, "
                " (SELECT COUNT(*) FROM traces t WHERE t.run_id=r.id) AS n_traces, "
                " (SELECT COUNT(*) FROM traces t WHERE t.run_id=r.id AND t.status='pass') AS n_pass "
                "FROM runs r ORDER BY r.created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_row_to_dict(r) for r in rows]

    # ----------------------------------------------------------------- traces
    def insert_trace(self, *, run_id: str, case_id: str, status: str = "error") -> str:
        trace_id = new_id("tr")
        with self._lock:
            self._conn.execute(
                "INSERT INTO traces (id, run_id, case_id, status) VALUES (?,?,?,?)",
                (trace_id, run_id, case_id, status),
            )
            self._conn.commit()
        return trace_id

    def update_trace(self, trace_id: str, **fields: Any) -> None:
        allowed = {
            "status",
            "steps",
            "in_tokens",
            "out_tokens",
            "cost_usd",
            "latency_ms",
            "final_output",
            "world_state",
        }
        bad = set(fields) - allowed
        if bad:
            raise ValueError(f"unknown trace fields: {sorted(bad)}")
        if "world_state" in fields and not isinstance(fields["world_state"], str):
            fields["world_state"] = stable_json_dumps(fields["world_state"])
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock:
            self._conn.execute(
                f"UPDATE traces SET {cols} WHERE id=?", (*fields.values(), trace_id)
            )
            self._conn.commit()

    def get_trace(self, trace_id: str) -> dict[str, Any] | None:
        return _row_to_dict(self._query_one("SELECT * FROM traces WHERE id=?", (trace_id,)))

    def traces_for_run(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM traces WHERE run_id=? ORDER BY case_id", (run_id,)
            ).fetchall()
        return [_row_to_dict(r) for r in rows]

    def trace_for_case(self, run_id: str, case_id: str) -> dict[str, Any] | None:
        return _row_to_dict(
            self._query_one("SELECT * FROM traces WHERE run_id=? AND case_id=?", (run_id, case_id))
        )

    # ------------------------------------------------------------------ spans
    def insert_span(
        self,
        *,
        trace_id: str,
        parent_id: str | None,
        kind: str,
        name: str,
        started_at: str,
        attributes: dict[str, Any] | None,
        status: str = "ok",
        error: str | None = None,
    ) -> str:
        span_id = new_id("sp")
        with self._lock:
            self._conn.execute(
                "INSERT INTO spans (id, trace_id, parent_id, kind, name, started_at, attributes, status, error) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    span_id,
                    trace_id,
                    parent_id,
                    kind,
                    name,
                    started_at,
                    stable_json_dumps(attributes or {}),
                    status,
                    error,
                ),
            )
            self._conn.commit()
        return span_id

    def update_span(self, span_id: str, **fields: Any) -> None:
        allowed = {"ended_at", "attributes", "status", "error"}
        bad = set(fields) - allowed
        if bad:
            raise ValueError(f"unknown span fields: {sorted(bad)}")
        if "attributes" in fields:
            fields["attributes"] = stable_json_dumps(fields["attributes"] or {})
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock:
            self._conn.execute(f"UPDATE spans SET {cols} WHERE id=?", (*fields.values(), span_id))
            self._conn.commit()

    def spans_for_trace(self, trace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM spans WHERE trace_id=? ORDER BY started_at, rowid", (trace_id,)
            ).fetchall()
        return [_row_to_dict(r) for r in rows]

    def spans_for_run(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT s.* FROM spans s JOIN traces t ON t.id=s.trace_id "
                "WHERE t.run_id=? ORDER BY s.started_at, s.rowid",
                (run_id,),
            ).fetchall()
        return [_row_to_dict(r) for r in rows]

    # ----------------------------------------------------------------- scores
    def insert_score(
        self,
        *,
        trace_id: str,
        scorer: str,
        value: float,
        rationale: str | None = None,
        judge_model: str | None = None,
        human_label: str | None = None,
    ) -> str:
        score_id = new_id("sc")
        with self._lock:
            self._conn.execute(
                "INSERT INTO scores (id, trace_id, scorer, value, rationale, judge_model, human_label, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    score_id,
                    trace_id,
                    scorer,
                    float(value),
                    rationale,
                    judge_model,
                    human_label,
                    now_iso(),
                ),
            )
            self._conn.commit()
        return score_id

    def scores_for_run(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT s.* FROM scores s JOIN traces t ON t.id=s.trace_id WHERE t.run_id=?",
                (run_id,),
            ).fetchall()
        return [_row_to_dict(r) for r in rows]

    def scores_for_trace(self, trace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM scores WHERE trace_id=?", (trace_id,)
            ).fetchall()
        return [_row_to_dict(r) for r in rows]

    def set_human_label(self, trace_id: str, scorer: str, label: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE scores SET human_label=? WHERE trace_id=? AND scorer=?",
                (label, trace_id, scorer),
            )
            self._conn.commit()

    def delete_run(self, run_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM scores WHERE trace_id IN (SELECT id FROM traces WHERE run_id=?)",
                (run_id,),
            )
            self._conn.execute(
                "DELETE FROM spans WHERE trace_id IN (SELECT id FROM traces WHERE run_id=?)",
                (run_id,),
            )
            self._conn.execute("DELETE FROM traces WHERE run_id=?", (run_id,))
            self._conn.execute("DELETE FROM runs WHERE id=?", (run_id,))
            self._conn.commit()

    # ------------------------------------------------------------------ misc
    def _query_one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchone()


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    for key in ("attributes", "meta", "world_state"):
        if key in data and isinstance(data[key], str):
            data[key] = read_json_text(data[key])
    return data


def read_json_text(text: str) -> Any:
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text

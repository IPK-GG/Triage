"""Run orchestration: isolated sandbox per case, concurrency, resume, error capture.

One bad case never aborts a run: its trace is marked `error` and the next case
starts with a fresh database.
"""

from __future__ import annotations

import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from agent import registry
from agent.react import ReActAgent
from evalharness import scorers
from evalharness.dataset import Case, Dataset
from evalharness.db import Store
from evalharness.llm import LLMClient, build_client
from evalharness.sdk import Tracer
from evalharness.util import now_iso, sha256_text, stable_json_dumps
from sandbox.env import Sandbox, build_case_dir, remove_case_dir


@dataclass
class RunSummary:
    run_id: str
    n_total: int
    n_pass: int
    n_fail: int
    n_error: int
    skipped: int
    cassette: dict[str, int] = field(default_factory=dict)

    @property
    def pass_rate(self) -> float:
        scored = self.n_pass + self.n_fail
        return self.n_pass / scored if scored else 0.0


def git_sha() -> str | None:
    try:
        return (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, timeout=5
            )
            .decode()
            .strip()
        )
    except Exception:  # noqa: BLE001 - no git / not a repo is fine
        return None


def config_hash(config: registry.AgentConfig, model: str) -> str:
    payload = {
        "agent": config.name,
        "flags": config.describe(),
        "model": model,
        "temperature": 0.0,
        "system_prompt_version": 1,
    }
    return sha256_text(stable_json_dumps(payload))[:16]


def run(
    dataset: Dataset,
    *,
    agent_name: str = "baseline",
    mode: str = "auto",
    concurrency: int = 4,
    resume: bool = False,
    run_id: str | None = None,
    db_path: str | Path = "data/eval.db",
    cassette_dir: str | Path = "cassettes",
    backend: str = "mock",
    model: str | None = None,
    limit: int | None = None,
    sandbox_root: str | Path = "sandbox_tmp",
    keep_sandbox: bool = False,
    progress: Callable[[str], None] | None = None,
) -> RunSummary:
    config = registry.get(agent_name)
    client = build_client(
        backend=backend, model=model, cassette_dir=str(cassette_dir), mode=mode
    )
    store = Store(db_path)
    cases = dataset.cases[:limit] if limit else list(dataset.cases)

    try:
        if run_id is None:
            run_id = store.create_run(
                dataset_version=f"{dataset.version}@{dataset.sha[:8]}",
                agent_version=config.name,
                model=client.model,
                config_hash=config_hash(config, client.model),
                git_sha=git_sha(),
                meta={
                    "agent_key": agent_name,
                    "backend": backend,
                    "cassette_mode": mode,
                    "concurrency": concurrency,
                    "dataset_sha": dataset.sha,
                    "started_at": now_iso(),
                },
            )
        else:
            store.finish_run(run_id, "running")

        skipped = _resume_filter(store, run_id, cases) if resume else set()
        todo = [c for c in cases if c.id not in skipped]

        if progress:
            progress(f"run {run_id}: {len(todo)} cases ({len(skipped)} skipped)")

        _run_cases(
            store=store,
            run_id=run_id,
            cases=todo,
            client=client,
            config=config,
            concurrency=concurrency,
            sandbox_root=sandbox_root,
            keep_sandbox=keep_sandbox,
            progress=progress,
        )

        traces = store.traces_for_run(run_id)
        n_pass = sum(1 for t in traces if t["status"] == "pass")
        n_fail = sum(1 for t in traces if t["status"] == "fail")
        n_error = sum(1 for t in traces if t["status"] == "error")
        summary = RunSummary(
            run_id=run_id,
            n_total=len(traces),
            n_pass=n_pass,
            n_fail=n_fail,
            n_error=n_error,
            skipped=len(skipped),
            cassette=client.cassettes.stats(),
        )
        store.finish_run(
            run_id,
            "completed",
            meta={
                "finished_at": now_iso(),
                "n_cases": summary.n_total,
                "n_pass": n_pass,
                "n_fail": n_fail,
                "n_error": n_error,
                "pass_rate": round(summary.pass_rate, 4),
                "cassette": summary.cassette,
            },
        )
        return summary
    finally:
        store.close()


def _resume_filter(store: Store, run_id: str, cases: list[Case]) -> set[str]:
    done = {
        t["case_id"]
        for t in store.traces_for_run(run_id)
        if t["status"] in {"pass", "fail"}
    }
    return {c.id for c in cases if c.id in done}


def _run_cases(
    *,
    store: Store,
    run_id: str,
    cases: list[Case],
    client: LLMClient,
    config: registry.AgentConfig,
    concurrency: int,
    sandbox_root: str | Path,
    keep_sandbox: bool,
    progress: Callable[[str], None] | None,
) -> None:
    lock = threading.Lock()
    counter = {"done": 0}

    def work(case: Case) -> None:
        _run_one(
            store=store,
            run_id=run_id,
            case=case,
            client=client,
            config=config,
            sandbox_root=sandbox_root,
            keep_sandbox=keep_sandbox,
        )
        with lock:
            counter["done"] += 1
            if progress and (counter["done"] % 10 == 0 or counter["done"] == len(cases)):
                progress(f"  {counter['done']}/{len(cases)} 完成")

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = [pool.submit(work, case) for case in cases]
        for future in futures:
            future.result()


def _run_one(
    *,
    store: Store,
    run_id: str,
    case: Case,
    client: LLMClient,
    config: registry.AgentConfig,
    sandbox_root: str | Path,
    keep_sandbox: bool,
) -> None:
    tracer = Tracer(store, run_id)
    trace = tracer.start_trace(case.id)
    case_dir = build_case_dir(sandbox_root, run_id, case.id)
    sandbox = Sandbox.create(case_dir, case.setup)
    try:
        agent = ReActAgent(client, config)
        result = agent.run(case, sandbox, tracer)
        world = sandbox.snapshot()
        spans = store.spans_for_trace(trace.id)
        tools_used = [s["name"] for s in spans if s["kind"] == "tool"]
        verdict = scorers.evaluate(case, result.final_output, world, tools_used)
        for name, value in verdict.scores.items():
            store.insert_score(
                trace_id=trace.id,
                scorer=name,
                value=value,
                rationale=verdict.rationale.get(name, ""),
            )
        tracer.end_trace(
            trace,
            final_output=result.final_output,
            world_state=world,
            status="pass" if verdict.passed else "fail",
        )
    except Exception as exc:  # noqa: BLE001 - one case must not kill the run
        tracer.end_trace(
            trace,
            final_output="",
            world_state={},
            status="error",
            error=f"{type(exc).__name__}: {exc}",
        )
    finally:
        sandbox.close()
        if not keep_sandbox and not os.environ.get("EVAL_KEEP_SANDBOX"):
            remove_case_dir(case_dir)

"""Command line interface: run / report / diff / calibrate / ladder / list."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evalharness import judge as judge_mod
from evalharness import report as report_mod
from evalharness.dataset import load as load_dataset
from evalharness.db import Store
from evalharness.runner import run as run_dataset

AGENTS = [
    "baseline",
    "fix-1-validation",
    "fix-2-control",
    "fix-3-completion",
    "fix-4-capability",
]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(prog="eval-harness", description="Agent evaluation harness")
    parser.add_argument("--db", default="data/eval.db", help="SQLite database path")
    parser.add_argument("--cassettes", default="cassettes", help="cassette directory")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run a dataset against an agent version")
    p_run.add_argument("--agent", default="baseline", choices=AGENTS)
    p_run.add_argument("--dataset", default="dataset/v1.jsonl")
    p_run.add_argument("--mode", default="auto", choices=["record", "replay", "auto"])
    p_run.add_argument("--backend", default="mock", choices=["mock", "openai"])
    p_run.add_argument("--model", default=None)
    p_run.add_argument("--concurrency", type=int, default=4)
    p_run.add_argument("--limit", type=int, default=None)
    p_run.add_argument("--resume", action="store_true")
    p_run.add_argument("--run-id", default=None, help="resume an existing run id")

    p_report = sub.add_parser("report", help="render a markdown report for one run")
    p_report.add_argument("--run", required=True)
    p_report.add_argument("--dataset", default="dataset/v1.jsonl")
    p_report.add_argument("--out", default=None)

    p_diff = sub.add_parser("diff", help="compare two runs")
    p_diff.add_argument("--base", required=True)
    p_diff.add_argument("--head", required=True)
    p_diff.add_argument("--dataset", default="dataset/v1.jsonl")
    p_diff.add_argument("--out", default=None)

    p_cal = sub.add_parser("calibrate", help="judge calibration (kappa / consistency / bias)")
    p_cal.add_argument("--run", required=True)
    p_cal.add_argument("--dataset", default="dataset/v1.jsonl")
    p_cal.add_argument("--n", type=int, default=100)
    p_cal.add_argument("--out", default=None)

    p_ladder = sub.add_parser("ladder", help="run the four-version ablation ladder")
    p_ladder.add_argument("--dataset", default="dataset/v1.jsonl")
    p_ladder.add_argument("--agents", default=",".join(AGENTS))
    p_ladder.add_argument("--mode", default="auto", choices=["record", "replay", "auto"])
    p_ladder.add_argument("--concurrency", type=int, default=4)
    p_ladder.add_argument("--calibrate", action="store_true", help="calibrate judge on baseline")
    p_ladder.add_argument("--n-calib", type=int, default=100)

    p_judge = sub.add_parser("judge", help="score every trace of a run with the LLM judge")
    p_judge.add_argument("--run", required=True)
    p_judge.add_argument("--dataset", default="dataset/v1.jsonl")
    p_judge.add_argument("--version", default="v1", choices=["v1", "v2"])

    p_list = sub.add_parser("list", help="list runs")
    p_list.add_argument("--limit", type=int, default=20)

    args = parser.parse_args(argv)
    db_path = args.db
    dataset = load_dataset(args.dataset) if getattr(args, "dataset", None) else None

    if args.command == "run":
        summary = run_dataset(
            dataset,
            agent_name=args.agent,
            mode=args.mode,
            concurrency=args.concurrency,
            resume=args.resume,
            run_id=args.run_id,
            db_path=db_path,
            cassette_dir=args.cassettes,
            backend=args.backend,
            model=args.model,
            limit=args.limit,
            progress=_progress,
        )
        print(f"run_id {summary.run_id}")
        with Store(db_path) as store:
            report_mod.print_summary(store, dataset, summary.run_id)
        return 0

    if args.command == "report":
        with Store(db_path) as store:
            out = args.out or f"reports/{args.run}.md"
            calibration = _load_calibration(args.run)
            path = report_mod.render_report(
                store=store, dataset=dataset, run_id=args.run, out_path=out, calibration=calibration
            )
            report_mod.print_summary(store, dataset, args.run)
            print(f"report {path}")
        return 0

    if args.command == "diff":
        with Store(db_path) as store:
            out = args.out or f"reports/diff_{args.base[:12]}_{args.head[:12]}.md"
            path = report_mod.render_diff(
                store=store, dataset=dataset, base_run=args.base, head_run=args.head, out_path=out
            )
            print(f"diff {path}")
        return 0

    if args.command == "calibrate":
        with Store(db_path) as store:
            result = judge_mod.calibrate(
                store=store, dataset=dataset, run_id=args.run, n=args.n, cassettes=args.cassettes
            )
            out = Path(args.out or f"reports/calibration_{args.run}.json")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
            for version, data in result["versions"].items():
                print(
                    f"{version}: kappa={data['kappa']:.3f} acc={data['accuracy']:.3f} "
                    f"self_consistency={data['self_consistency']:.3f} "
                    f"position_flip={data['position_flip_rate']:.3f} usable={data['usable']}"
                )
            print(f"calibration {out}")
        return 0

    if args.command == "ladder":
        agents = [a.strip() for a in args.agents.split(",") if a.strip()]
        with Store(db_path) as store:
            previous = None
            for agent in agents:
                summary = run_dataset(
                    dataset,
                    agent_name=agent,
                    mode=args.mode,
                    concurrency=args.concurrency,
                    db_path=db_path,
                    cassette_dir=args.cassettes,
                    progress=_progress,
                )
                report_mod.print_summary(store, dataset, summary.run_id)
                out = Path(f"reports/{summary.run_id}.md")
                calibration = None
                if args.calibrate and agent == agents[0]:
                    calibration = judge_mod.calibrate(
                        store=store,
                        dataset=dataset,
                        run_id=summary.run_id,
                        n=args.n_calib,
                        cassettes=args.cassettes,
                    )
                    cal_out = Path(f"reports/calibration_{summary.run_id}.json")
                    cal_out.parent.mkdir(parents=True, exist_ok=True)
                    cal_out.write_text(
                        json.dumps(calibration, ensure_ascii=False, indent=2, sort_keys=True),
                        encoding="utf-8",
                    )
                report_mod.render_report(
                    store=store,
                    dataset=dataset,
                    run_id=summary.run_id,
                    out_path=out,
                    calibration=calibration,
                )
                if previous:
                    diff_out = Path(f"reports/diff_{previous[:10]}_{summary.run_id[:10]}.md")
                    report_mod.render_diff(
                        store=store,
                        dataset=dataset,
                        base_run=previous,
                        head_run=summary.run_id,
                        out_path=diff_out,
                    )
                    print(f"diff {diff_out}")
                print(f"report {out}")
                previous = summary.run_id
        return 0

    if args.command == "judge":
        from evalharness.judge import Judge
        from evalharness.llm import build_client

        with Store(db_path) as store:
            client = build_client(
                backend="mock",
                model="mock-judge",
                cassette_dir=str(Path(args.cassettes) / "judge"),
                mode="auto",
            )
            judge = Judge(client, args.version)
            cases = {c.id: c for c in dataset.cases}
            scored = 0
            mean = 0.0
            for trace in store.traces_for_run(args.run):
                if trace["status"] not in {"pass", "fail"}:
                    continue
                case = cases.get(trace["case_id"])
                if case is None:
                    continue
                existing = {
                    s["scorer"] for s in store.scores_for_trace(trace["id"])
                }
                scorer = f"llm_judge_{args.version}"
                if scorer in existing:
                    continue
                result = judge.score(case, trace, sample=0, temperature=0.0)
                store.insert_score(
                    trace_id=trace["id"],
                    scorer=scorer,
                    value=float(result["value"]),
                    rationale=result["rationale"],
                    judge_model=f"mock-judge@{args.version}",
                )
                mean += float(result["value"])
                scored += 1
            print(f"judged {scored} traces, mean score {mean / scored:.3f}" if scored else "nothing to judge")
        return 0

    if args.command == "list":
        with Store(db_path) as store:
            for run in store.list_runs(args.limit):
                print(
                    f"{run['id']}  {run['agent_version']:<24s} "
                    f"{run['status']:<10s} pass={run.get('n_pass', 0)}/{run.get('n_traces', 0)}  "
                    f"{run['dataset_version']}"
                )
        return 0

    return 1


def _progress(message: str) -> None:
    print(message, flush=True)


def _load_calibration(run_id: str) -> dict | None:
    path = Path(f"reports/calibration_{run_id}.json")
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    raise SystemExit(main())

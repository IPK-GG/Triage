"""Contract tests for the Triage Web Console API (``docs/web/CONTRACT.md``).

Run from the repository root::

    python -m unittest qa.test_api -v

Design notes
------------
* ``unittest`` only — pytest is not installed in this environment.
* Every request goes through ``fastapi.testclient.TestClient``: no uvicorn, no
  port binding, so the suite cannot leave a server behind.
* The tests are *black box* against ``server.app``. The module is imported
  lazily/tolerantly (``app`` object or ``create_app()`` factory) so the same
  suite works for either style; when ``server/app.py`` does not exist yet every
  test class skips with an explicit reason instead of erroring.
* Read-only proof lives in two tests: a byte-level DB fingerprint taken before
  and after a GET storm, and a scan of every response body for write-SQL
  traces. The complementary source-level review is ``qa/review.md``.
* Expected numbers come from the frozen evidence, never from the server:
  ``reports/run_*.md``, ``reports/calibration_*.json`` and a read-only
  recomputation over ``data/eval.db`` / ``dataset/v1.jsonl``.
"""

from __future__ import annotations

import hashlib
import importlib
import inspect
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DB_PATH = ROOT / "data" / "eval.db"
REPORTS_DIR = ROOT / "reports"
SERVER_APP = ROOT / "server" / "app.py"

BASELINE = "run_9b1a3d5d0ef04831"
FINAL = "run_f339baf0eb794b1f"
MIDDLE_1 = "run_50d98047ee264de0"
MIDDLE_2 = "run_0b28e8655aca4a78"
ALL_RUNS = [BASELINE, MIDDLE_1, MIDDLE_2, FINAL]

# Failure attribution for the baseline, cross-checked against
# reports/run_9b1a3d5d0ef04831.md and a read-only recomputation with
# evalharness.attribution over data/eval.db + dataset/v1.jsonl.
BASELINE_ATTRIBUTION = {
    "tool_arg_error": 17,
    "premature_stop": 13,
    "wrong_tool": 12,
    "ignored_result": 11,
    "loop": 6,
    "context_overflow": 5,
    "format_error": 4,
}
ATTRIBUTION_TOTAL = 68

# (n, pass) per family for the baseline; reports/run_9b1a3d5d0ef04831.md §3.
BASELINE_FAMILIES = {
    "aggregate": (5, 0),
    "already_refunded": (5, 0),
    "ambiguous": (6, 0),
    "delivered_shipping": (6, 0),
    "format_trap": (4, 0),
    "long_context": (5, 0),
    "no_notify": (8, 0),
    "out_of_window": (5, 0),
    "partial_request": (6, 0),
    "simple_full": (48, 48),
    "ticket_flow": (7, 0),
    "transient": (5, 0),
    "unknown_order": (6, 0),
}

# A failed baseline trace with attributable evidence: case t_049,
# tool_arg_error "退款金额 199.00 违反政策（应为 179.00 / OK_DELIVERED）".
FAIL_TRACE = "tr_1fea53eca3a84db7"
FAIL_CASE = "t_049"
PASS_TRACE = "tr_23bee8bdb6a343ee"

WRITE_SQL_RE = re.compile(
    r"\b(?:INSERT\s+INTO|UPDATE\s+[A-Za-z_][\w$]*\s+SET|DELETE\s+FROM|"
    r"REPLACE\s+INTO|DROP\s+(?:TABLE|INDEX|VIEW|TRIGGER)|"
    r"CREATE\s+(?:TABLE|INDEX|VIEW|TRIGGER)|ALTER\s+TABLE|TRUNCATE\s+TABLE)\b",
    re.IGNORECASE,
)
WRITE_KEYS = {"inserted", "updated", "deleted", "committed", "write", "wrote", "mutated"}


# --------------------------------------------------------------------------- #
# app discovery
# --------------------------------------------------------------------------- #
def _app_from_module(module, db_path: str | Path | None = None):
    """Return an ASGI app from a loaded ``server.app`` module."""
    factories = ("create_app", "make_app", "build_app")
    if db_path is not None:
        for name in factories:
            factory = getattr(module, name, None)
            if not callable(factory):
                continue
            try:
                signature = inspect.signature(factory)
            except (TypeError, ValueError):
                continue
            for param in ("db_path", "path", "db", "database", "db_file"):
                if param in signature.parameters:
                    return factory(**{param: str(db_path)})
            positional = [
                p
                for p in signature.parameters.values()
                if p.kind
                in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            if len(positional) == 1 and positional[0].default is inspect.Parameter.empty:
                return factory(str(db_path))

    app = getattr(module, "app", None)
    if app is not None and not callable(app):
        return app
    for name in factories:
        factory = getattr(module, name, None)
        if callable(factory):
            return factory()
    if app is not None:
        return app
    raise RuntimeError("server.app exposes neither an `app` object nor a create_app() factory")


def load_app(db_path: str | Path | None = None):
    module = importlib.import_module("server.app")
    return _app_from_module(module, db_path)


def _load_app_safely():
    if not SERVER_APP.exists():
        return None, f"{SERVER_APP.relative_to(ROOT)} does not exist yet"
    try:
        return load_app(), None
    except Exception as exc:  # pragma: no cover - depends on implementation
        return None, f"{type(exc).__name__}: {exc}"


APP, APP_ERROR = _load_app_safely()
SKIP_REASON = f"server/app.py not ready ({APP_ERROR})"

try:  # imported lazily so the skip reason stays readable if deps are missing
    from fastapi.testclient import TestClient
except Exception as _exc:  # pragma: no cover
    TestClient = None  # type: ignore[assignment]
    SKIP_REASON = f"fastapi.testclient unavailable: {_exc}"


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def db_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def db_rows(sql: str, params: tuple = ()) -> list[dict]:
    with closing(db_connect()) as conn:
        return [dict(row) for row in conn.execute(sql, params)]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def db_fingerprint() -> dict:
    stat = DB_PATH.stat()
    with closing(db_connect()) as conn:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("runs", "traces", "spans", "scores")
        }
        ids = hashlib.sha256()
        for table in ("runs", "traces", "spans", "scores"):
            for (row_id,) in conn.execute(f"SELECT id FROM {table} ORDER BY id"):
                ids.update(str(row_id).encode("utf-8"))
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    sidecars = sorted(p.name for p in DB_PATH.parent.iterdir() if p.name.startswith("eval.db"))
    return {
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "sha256": sha256_file(DB_PATH),
        "counts": counts,
        "ids": ids.hexdigest(),
        "journal_mode": journal_mode,
        "sidecars": sidecars,
    }


def walk_json_keys(node, out: set[str]) -> None:
    if isinstance(node, dict):
        out.update(node.keys())
        for value in node.values():
            walk_json_keys(value, out)
    elif isinstance(node, list):
        for item in node:
            walk_json_keys(item, out)


class ApiTestCase(TestCase):
    """Base class: one TestClient per class, skipped when the app is absent."""

    client = None

    @classmethod
    def setUpClass(cls) -> None:
        if APP is None:
            raise unittest.SkipTest(SKIP_REASON)
        if TestClient is None:
            raise unittest.SkipTest(SKIP_REASON)
        cls._client_cm = TestClient(APP)
        try:
            cls.client = cls._client_cm.__enter__()
        except Exception as exc:  # lifespan failure is a finding, not a skip
            raise AssertionError(f"TestClient lifespan failed: {type(exc).__name__}: {exc}") from exc

    @classmethod
    def tearDownClass(cls) -> None:
        cm = getattr(cls, "_client_cm", None)
        if cm is not None:
            cm.__exit__(None, None, None)
            cls._client_cm = None

    # -- request helpers ---------------------------------------------------- #
    def get_json(self, url: str, expected: int = 200) -> dict:
        response = self.client.get(url)
        self.assertEqual(
            response.status_code,
            expected,
            f"GET {url} -> {response.status_code}, body={response.text[:300]!r}",
        )
        self.assertIn("application/json", response.headers.get("content-type", ""), url)
        return response.json()

    def get(self, url: str) -> "object":
        return self.client.get(url)

    # -- assertion helpers -------------------------------------------------- #
    def assert_close(self, actual, expected: float, tolerance: float, label: str) -> None:
        self.assertIsInstance(actual, (int, float), f"{label} must be numeric, got {type(actual)!r}")
        self.assertFalse(
            isinstance(actual, bool), f"{label} must be numeric, got bool"
        )
        self.assertLessEqual(
            abs(float(actual) - float(expected)),
            tolerance,
            f"{label}={actual!r}, expected {expected}±{tolerance}",
        )

    def assert_iso(self, value, label: str) -> None:
        self.assertIsInstance(value, str, f"{label} must be an ISO8601 string")
        self.assertRegex(
            value,
            r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}",
            f"{label}={value!r} is not ISO8601",
        )


# --------------------------------------------------------------------------- #
# A1: health
# --------------------------------------------------------------------------- #
class ContractHealthTests(ApiTestCase):
    def test_health_ok(self) -> None:
        body = self.get_json("/api/health")
        self.assertEqual(body.get("status"), "ok", body)
        self.assertIsInstance(body.get("db"), str)
        db_field = str(body["db"]).replace("\\", "/")
        self.assertTrue(
            db_field.endswith("data/eval.db") or db_field.endswith("eval.db"),
            f"health.db should point at data/eval.db, got {db_field!r}",
        )
        self.assertEqual(body.get("runs"), 4, f"health.runs should be 4 (known runs), got {body.get('runs')!r}")


# --------------------------------------------------------------------------- #
# A2/B1/B2: runs list
# --------------------------------------------------------------------------- #
class ContractRunsTests(ApiTestCase):
    REQUIRED_FIELDS = (
        "id",
        "created_at",
        "agent_version",
        "agent_key",
        "dataset_version",
        "model",
        "status",
        "n_traces",
        "n_pass",
        "pass_rate",
        "config_hash",
        "git_sha",
    )

    def test_lists_all_known_runs(self) -> None:
        body = self.get_json("/api/runs?limit=50")
        self.assertIn("runs", body)
        runs = body["runs"]
        self.assertIsInstance(runs, list)
        self.assertEqual({run["id"] for run in runs}, set(ALL_RUNS), f"runs={[r.get('id') for r in runs]}")
        self.assertEqual(len(runs), 4)

    def test_run_row_shape_and_counts(self) -> None:
        runs = {run["id"]: run for run in self.get_json("/api/runs?limit=50")["runs"]}
        expected_pass = {BASELINE: 48, MIDDLE_1: 60, MIDDLE_2: 70, FINAL: 82}
        expected_agent = {
            BASELINE: ("react-baseline", "baseline"),
            MIDDLE_1: ("react-fix1-validation", "fix-1-validation"),
            MIDDLE_2: ("react-fix2-control", "fix-2-control"),
            FINAL: ("react-fix3-completion", "fix-3-completion"),
        }
        for run_id, run in runs.items():
            for field in self.REQUIRED_FIELDS:
                self.assertIn(field, run, f"{run_id} missing {field}")
            self.assert_iso(run["created_at"], f"{run_id}.created_at")
            self.assertEqual(run["status"], "completed", f"{run_id}.status")
            self.assertEqual(run["dataset_version"], "v1@9b366662", f"{run_id}.dataset_version")
            self.assertEqual(run["model"], "mock-support-model", f"{run_id}.model")
            self.assertEqual(run["n_traces"], 116, f"{run_id}.n_traces")
            self.assertEqual(run["n_pass"], expected_pass[run_id], f"{run_id}.n_pass")
            self.assertIsInstance(run["config_hash"], str)
            self.assertGreater(len(run["config_hash"]), 0, f"{run_id}.config_hash empty")
            self.assertIsNone(run["git_sha"], f"{run_id}.git_sha should be null in this dataset")
            self.assertEqual(
                (run["agent_version"], run["agent_key"]),
                expected_agent[run_id],
                f"{run_id} agent identity",
            )

    def test_pass_rates_match_reports(self) -> None:
        runs = {run["id"]: run for run in self.get_json("/api/runs?limit=50")["runs"]}
        # §6.3: numbers must agree with reports/run_*.md.
        expectations = {
            BASELINE: (0.4138, 0.002),
            MIDDLE_1: (0.5172, 0.002),
            MIDDLE_2: (0.6034, 0.002),
            FINAL: (0.7069, 0.002),
        }
        for run_id, (expected, tolerance) in expectations.items():
            self.assert_close(runs[run_id]["pass_rate"], expected, tolerance, f"{run_id}.pass_rate")

    def test_limit_is_honoured(self) -> None:
        body = self.get_json("/api/runs?limit=2")
        self.assertEqual(len(body["runs"]), 2, body)
        self.assertTrue({run["id"] for run in body["runs"]} <= set(ALL_RUNS))

    def test_ordering_is_deterministic(self) -> None:
        runs = self.get_json("/api/runs?limit=50")["runs"]
        created = [run["created_at"] for run in runs]
        self.assertTrue(
            created == sorted(created) or created == sorted(created, reverse=True),
            f"run list must be ordered by created_at, got {created}",
        )
        # Newest-first is what the UI expects; accept ascending too but flag it.
        if created == sorted(created):
            self.skipTest("runs are ordered oldest-first; UI expects newest-first (see qa/REPORT.md)")


# --------------------------------------------------------------------------- #
# A3/B3-B7: run detail
# --------------------------------------------------------------------------- #
class ContractRunDetailTests(ApiTestCase):
    METRIC_KEYS = (
        "n",
        "n_pass",
        "n_fail",
        "n_error",
        "pass_rate",
        "avg_steps",
        "tokens_per_task",
        "cost_per_task",
        "total_cost",
        "p50_latency_ms",
        "p95_latency_ms",
        "tool_error_rate",
    )

    def detail(self, run_id: str = BASELINE) -> dict:
        body = self.get_json(f"/api/runs/{run_id}")
        for key in ("run", "metrics", "families", "attribution", "judge"):
            self.assertIn(key, body, f"/api/runs/{run_id} missing top-level {key!r}")
        self.assertEqual(body["run"]["id"], run_id)
        return body

    def test_metrics_match_report(self) -> None:
        metrics = self.detail()["metrics"]
        for key in self.METRIC_KEYS:
            self.assertIn(key, metrics, f"metrics missing {key!r}")
        self.assertEqual(metrics["n"], 116)
        self.assertEqual(metrics["n_pass"], 48)
        self.assertEqual(metrics["n_fail"], 68)
        self.assertEqual(metrics["n_error"], 0)
        self.assert_close(metrics["pass_rate"], 0.4138, 0.002, "metrics.pass_rate")
        self.assert_close(metrics["avg_steps"], 4.4828, 0.01, "metrics.avg_steps")
        self.assert_close(metrics["tokens_per_task"], 3714.92, 1.5, "metrics.tokens_per_task")
        self.assert_close(metrics["cost_per_task"], 0.001120989, 1e-5, "metrics.cost_per_task")
        self.assert_close(metrics["total_cost"], 0.130035, 1e-5, "metrics.total_cost")
        self.assert_close(metrics["p50_latency_ms"], 90.5, 1.5, "metrics.p50_latency_ms")
        self.assert_close(metrics["p95_latency_ms"], 120.5, 1.5, "metrics.p95_latency_ms")
        self.assert_close(metrics["tool_error_rate"], 0.0569, 0.002, "metrics.tool_error_rate")

    def test_final_run_metrics(self) -> None:
        metrics = self.detail(FINAL)["metrics"]
        self.assertEqual(metrics["n"], 116)
        self.assertEqual(metrics["n_pass"], 82)
        self.assertEqual(metrics["n_fail"], 34)
        self.assertEqual(metrics["n_error"], 0)
        self.assert_close(metrics["pass_rate"], 0.7069, 0.002, "final.pass_rate")
        self.assert_close(metrics["avg_steps"], 5.1466, 0.01, "final.avg_steps")
        self.assert_close(metrics["tokens_per_task"], 3927.92, 1.5, "final.tokens_per_task")
        self.assert_close(metrics["cost_per_task"], 0.001202619, 1e-5, "final.cost_per_task")
        self.assert_close(metrics["total_cost"], 0.139504, 1e-5, "final.total_cost")
        self.assert_close(metrics["p95_latency_ms"], 236.5, 1.5, "final.p95_latency_ms")
        self.assert_close(metrics["tool_error_rate"], 0.0502, 0.002, "final.tool_error_rate")

    def test_families_match_report(self) -> None:
        families = self.detail()["families"]
        self.assertIsInstance(families, list)
        self.assertEqual(len(families), len(BASELINE_FAMILIES), f"families={families}")
        observed = {}
        for row in families:
            for key in ("family", "n", "pass", "pass_rate"):
                self.assertIn(key, row, f"family row missing {key!r}: {row}")
            observed[row["family"]] = (row["n"], row["pass"])
            self.assert_close(
                row["pass_rate"],
                row["pass"] / row["n"] if row["n"] else 0.0,
                1e-6,
                f"family {row['family']}.pass_rate",
            )
        self.assertEqual(observed, BASELINE_FAMILIES)
        self.assertEqual(sum(n for n, _ in observed.values()), 116)

    def test_attribution_matches_report(self) -> None:
        attribution = self.detail()["attribution"]
        self.assertIn("total", attribution)
        self.assertIn("counts", attribution)
        counts = {key: value for key, value in attribution["counts"].items() if value}
        self.assertEqual(counts, BASELINE_ATTRIBUTION, f"attribution counts={attribution['counts']}")
        self.assertEqual(attribution["total"], ATTRIBUTION_TOTAL)
        self.assertEqual(sum(attribution["counts"].values()), ATTRIBUTION_TOTAL)

    def test_judge_calibration_baseline(self) -> None:
        judge = self.detail()["judge"]
        self.assertIsNotNone(judge, "baseline has reports/calibration_run_9b1a3d5d0ef04831.json -> judge must not be null")
        self.assertEqual(judge.get("run_id"), BASELINE)
        versions = judge.get("versions")
        self.assertIsInstance(versions, dict, f"judge.versions={versions!r}")
        self.assertEqual(set(versions), {"v1", "v2"}, versions)
        for version, expected in (
            ("v1", {"kappa": 0.5071, "accuracy": 0.75, "self_consistency": 0.66,
                    "position_flip_rate": 0.70, "usable": False, "n": 100}),
            ("v2", {"kappa": 0.8104, "accuracy": 0.91, "self_consistency": 0.69,
                    "position_flip_rate": 0.09, "usable": True, "n": 100}),
        ):
            row = versions[version]
            for key in ("kappa", "accuracy", "self_consistency", "position_flip_rate", "usable", "n"):
                self.assertIn(key, row, f"judge.{version} missing {key!r}")
            self.assert_close(row["kappa"], expected["kappa"], 0.001, f"judge.{version}.kappa")
            self.assert_close(row["accuracy"], expected["accuracy"], 0.005, f"judge.{version}.accuracy")
            self.assert_close(
                row["self_consistency"], expected["self_consistency"], 0.005, f"judge.{version}.self_consistency"
            )
            self.assert_close(
                row["position_flip_rate"],
                expected["position_flip_rate"],
                0.005,
                f"judge.{version}.position_flip_rate",
            )
            self.assertIs(row["usable"], expected["usable"], f"judge.{version}.usable")
            self.assertEqual(row["n"], expected["n"], f"judge.{version}.n")

    def test_judge_is_null_without_calibration_file(self) -> None:
        self.assertFalse(
            (REPORTS_DIR / f"calibration_{FINAL}.json").exists(),
            "fixture changed: final run now has a calibration file",
        )
        self.assertIsNone(self.detail(FINAL)["judge"], "no calibration file -> judge must be null (contract §5.3)")

    def test_unknown_run_404(self) -> None:
        self.get_json("/api/runs/run_does_not_exist_00000000", expected=404)

    def test_pass_rate_confidence_interval(self) -> None:
        metrics = self.detail()["metrics"]
        interval = metrics.get("pass_rate_ci")
        self.assertIsInstance(interval, list, interval)
        self.assertEqual(len(interval), 2, interval)
        low, high = interval
        self.assertLess(low, metrics["pass_rate"], interval)
        self.assertGreater(high, metrics["pass_rate"], interval)
        self.assertLessEqual(low, high)


# --------------------------------------------------------------------------- #
# A4-A7: traces list
# --------------------------------------------------------------------------- #
class ContractTracesTests(ApiTestCase):
    TRACE_FIELDS = (
        "id",
        "case_id",
        "family",
        "status",
        "steps",
        "in_tokens",
        "out_tokens",
        "cost_usd",
        "latency_ms",
        "final_output_preview",
    )

    def traces(self, run_id: str = BASELINE, query: str = "") -> dict:
        return self.get_json(f"/api/runs/{run_id}/traces{query}")

    def test_lists_all_traces(self) -> None:
        body = self.traces(query="?limit=200")
        self.assertIn("total", body)
        self.assertIn("traces", body)
        self.assertEqual(body["total"], 116)
        self.assertEqual(len(body["traces"]), 116)
        for row in body["traces"]:
            for field in self.TRACE_FIELDS:
                self.assertIn(field, row, f"trace row missing {field!r}: {row}")
            self.assertEqual(row["status"], row["status"].lower())
            self.assertIn(row["status"], {"pass", "fail", "error"})
            self.assertIsInstance(row["steps"], int)
            self.assertIsInstance(row["in_tokens"], int)
            self.assertIsInstance(row["out_tokens"], int)
            self.assertIsInstance(row["latency_ms"], (int, float))

    def test_status_filter(self) -> None:
        for status, expected in (("pass", 48), ("fail", 68), ("error", 0)):
            body = self.traces(query=f"?status={status}")
            self.assertEqual(body["total"], expected, f"status={status}: {body['total']}")
            self.assertEqual(len(body["traces"]), expected, f"status={status} page size")
            for row in body["traces"]:
                self.assertEqual(row["status"], status, row["id"])

    def test_family_filter(self) -> None:
        body = self.traces(query="?family=simple_full")
        self.assertEqual(body["total"], 48, body.get("total"))
        for row in body["traces"]:
            self.assertEqual(row["family"], "simple_full")
        combined = self.traces(query="?family=delivered_shipping&status=fail")
        self.assertEqual(combined["total"], 6, combined.get("total"))
        for row in combined["traces"]:
            self.assertEqual((row["family"], row["status"]), ("delivered_shipping", "fail"))

    def test_pagination(self) -> None:
        page1 = self.traces(query="?limit=10&offset=0")
        self.assertEqual(len(page1["traces"]), 10)
        self.assertEqual(page1["total"], 116)
        page2 = self.traces(query="?limit=10&offset=10")
        self.assertEqual(len(page2["traces"]), 10)
        self.assertEqual(page2["total"], 116)
        ids1 = {row["id"] for row in page1["traces"]}
        ids2 = {row["id"] for row in page2["traces"]}
        self.assertFalse(ids1 & ids2, "offset must not repeat rows")
        tail = self.traces(query="?limit=100&offset=110")
        self.assertEqual(len(tail["traces"]), 6)
        empty = self.traces(query="?limit=100&offset=500")
        self.assertEqual(empty["traces"], [])
        self.assertEqual(empty["total"], 116, "total is the filtered count, not the page size")

    def test_invalid_status_is_4xx_not_500(self) -> None:
        response = self.get(f"/api/runs/{BASELINE}/traces?status=bogus")
        self.assertIn(response.status_code, (400, 422), f"status=bogus -> {response.status_code}")
        if response.headers.get("content-type", "").startswith("application/json"):
            self.assertIn("detail", response.json())

    def test_unknown_run_404(self) -> None:
        self.get_json("/api/runs/run_unknown_000000000000/traces", expected=404)

    def test_preview_is_a_prefix_of_final_output(self) -> None:
        body = self.traces(query="?limit=200")
        with closing(db_connect()) as conn:
            outputs = {
                row["id"]: row["final_output"]
                for row in conn.execute(
                    "SELECT id, final_output FROM traces WHERE run_id=?", (BASELINE,)
                )
            }
        checked = 0
        for row in body["traces"]:
            preview = row.get("final_output_preview")
            full = outputs.get(row["id"])
            if not full:
                continue
            self.assertIsInstance(preview, str, f"{row['id']}.final_output_preview")
            self.assertTrue(preview, f"{row['id']}.final_output_preview is empty")
            self.assertTrue(
                full.startswith(preview.strip().rstrip("…")[:20]),
                f"{row['id']}.final_output_preview is not a prefix of final_output",
            )
            checked += 1
        self.assertGreater(checked, 100, "expected most traces to have a final_output")


# --------------------------------------------------------------------------- #
# A8-A9: trace detail + span tree
# --------------------------------------------------------------------------- #
class ContractTraceDetailTests(ApiTestCase):
    def detail(self, trace_id: str = FAIL_TRACE) -> dict:
        body = self.get_json(f"/api/traces/{trace_id}")
        for key in ("trace", "case", "spans", "scores", "attribution"):
            self.assertIn(key, body, f"/api/traces/{trace_id} missing top-level {key!r}")
        return body

    def test_trace_row_fields(self) -> None:
        body = self.detail()
        trace = body["trace"]
        with closing(db_connect()) as conn:
            row = dict(conn.execute("SELECT * FROM traces WHERE id=?", (FAIL_TRACE,)).fetchone())
        for column in row:
            self.assertIn(column, trace, f"trace object must contain DB column {column!r}")
        self.assertEqual(trace["id"], FAIL_TRACE)
        self.assertEqual(trace["run_id"], BASELINE)
        self.assertEqual(trace["case_id"], FAIL_CASE)
        self.assertEqual(trace["status"], "fail")
        self.assertEqual(trace["steps"], 5)
        self.assertIsInstance(trace["final_output"], str)
        self.assertTrue(trace["final_output"])
        world_state = trace["world_state"]
        if isinstance(world_state, str):
            self.assertIsInstance(json.loads(world_state), (dict, list), "world_state is not JSON")
        else:
            self.assertIsInstance(world_state, (dict, list), f"world_state={type(world_state)!r}")

    def test_case_metadata(self) -> None:
        case = self.detail()["case"]
        for key in ("id", "goal", "family", "difficulty", "gold_steps", "must_contain", "must_not_contain"):
            self.assertIn(key, case, f"case missing {key!r}")
        self.assertEqual(case["id"], FAIL_CASE)
        self.assertEqual(case["family"], "delivered_shipping")
        self.assertEqual(case["difficulty"], "normal")
        self.assertIsInstance(case["goal"], str)
        self.assertTrue(case["goal"])
        self.assertEqual(
            list(case["gold_steps"]),
            ["search_customer", "get_order", "issue_refund", "send_email"],
        )
        self.assertIn("O2049", case["must_contain"])

    def test_span_tree_matches_db(self) -> None:
        body = self.detail()
        roots = body["spans"]
        self.assertIsInstance(roots, list)
        with closing(db_connect()) as conn:
            db_spans = {
                row["id"]: dict(row)
                for row in conn.execute("SELECT * FROM spans WHERE trace_id=?", (FAIL_TRACE,))
            }
        self.assertTrue(db_spans, "fixture missing spans")
        nested_parent: dict[str, str | None] = {}
        seen: set[str] = set()

        def walk(nodes, parent_id, depth=0):
            self.assertLess(depth, 32, "span tree too deep (cycle?)")
            for node in nodes:
                self.assertIsInstance(node, dict, f"span node must be an object: {node!r}")
                span_id = node.get("id")
                self.assertIn(span_id, db_spans, f"span {span_id!r} not in DB")
                self.assertNotIn(span_id, seen, f"span {span_id!r} appears twice in the tree")
                seen.add(span_id)
                nested_parent[span_id] = parent_id
                children = node.get("children", [])
                self.assertIsInstance(children, list, f"{span_id}.children must be a list")
                walk(children, span_id, depth + 1)

        walk(roots, None)
        self.assertEqual(seen, set(db_spans), "tree must contain every stored span exactly once")
        for span_id, db_row in db_spans.items():
            self.assertEqual(
                nested_parent[span_id],
                db_row["parent_id"],
                f"span {span_id} misplaced: nested under {nested_parent[span_id]!r}, "
                f"DB parent_id={db_row['parent_id']!r}",
            )
        # The shipped fixtures happen to be flat; the invariant above is what
        # makes nesting verifiable when parent_id is used.
        child_count = sum(1 for row in db_spans.values() if row["parent_id"])
        if child_count == 0:
            for node in roots:
                self.assertIsNone(node.get("parent_id"), "flat fixture: every root has parent_id=None")

    def test_span_node_shape(self) -> None:
        body = self.detail()
        nodes = list(body["spans"])
        collected = []
        while nodes:
            node = nodes.pop()
            collected.append(node)
            nodes.extend(node.get("children") or [])
        self.assertGreater(len(collected), 0)
        for node in collected:
            for key in (
                "id", "parent_id", "kind", "name", "started_at", "ended_at",
                "status", "error", "duration_ms", "attributes", "children",
            ):
                self.assertIn(key, node, f"span {node.get('id')} missing {key!r}")
            self.assertIsInstance(node["attributes"], dict, f"span {node['id']}.attributes")
            self.assertGreaterEqual(node["duration_ms"], 0, f"span {node['id']}.duration_ms")
            self.assert_iso(node["started_at"], f"span {node['id']}.started_at")
            if node.get("ended_at") is not None:
                self.assert_iso(node["ended_at"], f"span {node['id']}.ended_at")
            self.assertIn(node["kind"], {"llm", "tool", "guard", "parse", "final"}, node["kind"])
            self.assertIn(node["status"], {"ok", "error"}, node["status"])

    def test_scores_match_db(self) -> None:
        scores = self.detail()["scores"]
        with closing(db_connect()) as conn:
            db_scores = {
                row["scorer"]: row["value"]
                for row in conn.execute("SELECT scorer, value FROM scores WHERE trace_id=?", (FAIL_TRACE,))
            }
        self.assertTrue(db_scores)
        self.assertEqual({row["scorer"] for row in scores}, set(db_scores))
        for row in scores:
            for key in ("scorer", "value", "rationale", "judge_model"):
                self.assertIn(key, row, f"score row missing {key!r}")
            self.assert_close(row["value"], db_scores[row["scorer"]], 1e-9, f"score {row['scorer']}")

    def test_attribution_for_failed_trace(self) -> None:
        attribution = self.detail()["attribution"]
        self.assertIsNotNone(attribution, "failed trace must expose attribution")
        self.assertEqual(attribution.get("category"), "tool_arg_error", attribution)
        self.assertIsInstance(attribution.get("evidence"), str)
        self.assertTrue(attribution["evidence"].strip(), "attribution.evidence must be non-empty")

    def test_pass_trace_attribution_is_absent_or_none(self) -> None:
        body = self.detail(PASS_TRACE)
        self.assertEqual(body["trace"]["status"], "pass")
        attribution = body["attribution"]
        if attribution is not None:
            self.assertIn(
                attribution.get("category"),
                {"none", "pass"},
                f"passing trace should have no failure category, got {attribution!r}",
            )

    def test_unknown_trace_404(self) -> None:
        self.get_json("/api/traces/tr_0000000000000000", expected=404)


# --------------------------------------------------------------------------- #
# A10: report
# --------------------------------------------------------------------------- #
class ContractReportTests(ApiTestCase):
    def test_report_matches_file(self) -> None:
        body = self.get_json(f"/api/runs/{BASELINE}/report")
        self.assertEqual(body.get("run_id"), BASELINE)
        markdown = body.get("markdown")
        self.assertIsInstance(markdown, str)
        source = (REPORTS_DIR / f"{BASELINE}.md").read_text(encoding="utf-8")
        self.assertEqual(
            markdown.replace("\r\n", "\n").strip(),
            source.replace("\r\n", "\n").strip(),
            "report endpoint must return reports/run_<id>.md verbatim",
        )
        for marker in ("# eval-harness", "41.4%", "48/116", "| `tool_arg_error` | 17 |", "simple_full", "100.0%"):
            self.assertIn(marker, markdown, f"report missing {marker!r}")
        self.assertIn("0.507", markdown)
        self.assertIn("0.810", markdown)

    def test_final_report_numbers(self) -> None:
        body = self.get_json(f"/api/runs/{FINAL}/report")
        self.assertEqual(body.get("run_id"), FINAL)
        markdown = body["markdown"]
        for marker in ("70.7%", "82/116", "| `tool_arg_error` | 10 |", "delivered_shipping"):
            self.assertIn(marker, markdown, f"final report missing {marker!r}")

    def test_report_unknown_run_404(self) -> None:
        self.get_json("/api/runs/run_0000000000000000/report", expected=404)

    def test_report_path_traversal_blocked(self) -> None:
        payloads = [
            "../../README",
            "../../data/eval.db",
            "..%2F..%2FREADME",
            "run_9b1a3d5d0ef04831/../../README",
            "../../../etc/passwd",
            "..\\..\\README.md",
        ]
        for payload in payloads:
            from urllib.parse import quote

            url = f"/api/runs/{quote(payload, safe='')}/report"
            response = self.get(url)
            self.assertIn(
                response.status_code,
                (400, 404),
                f"traversal {payload!r} -> {response.status_code}, body={response.text[:200]!r}",
            )
            body = response.text
            self.assertNotIn("SQLite format 3", body)
            self.assertNotIn("PYTHON", body)
            self.assertNotIn("Triage", body[:0] + body)  # README starts with the project name


# --------------------------------------------------------------------------- #
# A11/B8: diff
# --------------------------------------------------------------------------- #
class ContractDiffTests(ApiTestCase):
    def diff(self, base: str = BASELINE, head: str = FINAL, expected: int = 200) -> dict:
        return self.get_json(f"/api/diff?base={base}&head={head}", expected=expected)

    def test_shape(self) -> None:
        body = self.diff()
        for key in ("base", "head", "delta", "families", "attribution"):
            self.assertIn(key, body, f"diff missing {key!r}")
        for side in ("base", "head"):
            for key in (
                "id", "agent_version", "pass_rate", "avg_steps", "tokens_per_task",
                "cost_per_task", "p95_latency_ms", "tool_error_rate",
            ):
                self.assertIn(key, body[side], f"diff.{side} missing {key!r}")
        self.assertEqual(body["base"]["id"], BASELINE)
        self.assertEqual(body["head"]["id"], FINAL)
        self.assertEqual(body["base"]["agent_version"], "react-baseline")
        self.assertEqual(body["head"]["agent_version"], "react-fix3-completion")
        for key in (
            "pass_rate_pp", "avg_steps", "tokens_per_task", "cost_per_task",
            "p95_latency_ms", "tool_error_rate_pp",
        ):
            self.assertIn(key, body["delta"], f"diff.delta missing {key!r}")

    def test_numbers(self) -> None:
        body = self.diff()
        delta = body["delta"]
        self.assert_close(delta["pass_rate_pp"], (0.7069 - 0.4138) * 100, 0.2, "delta.pass_rate_pp")
        self.assert_close(delta["avg_steps"], 5.1466 - 4.4828, 0.02, "delta.avg_steps")
        self.assert_close(delta["tokens_per_task"], 3927.92 - 3714.92, 2.0, "delta.tokens_per_task")
        self.assert_close(
            delta["cost_per_task"], 0.001202619 - 0.001120989, 2e-6, "delta.cost_per_task"
        )
        self.assert_close(delta["p95_latency_ms"], 236.5 - 120.5, 2.0, "delta.p95_latency_ms")
        # Contract example shows 0.2 (percentage points); compute both readings.
        tool_delta_pp = (0.0502 - 0.0569) * 100
        self.assertTrue(
            abs(delta["tool_error_rate_pp"] - tool_delta_pp) <= 0.05
            or abs(delta["tool_error_rate_pp"] - (0.0502 - 0.0569)) <= 0.0005,
            f"delta.tool_error_rate_pp={delta['tool_error_rate_pp']!r} is neither pp ({tool_delta_pp:.4f}) "
            "nor ratio (see qa/PLAN.md §2 ambiguity #2)",
        )

    def test_families(self) -> None:
        families = {row["family"]: row for row in self.diff()["families"]}
        self.assertEqual(len(families), len(BASELINE_FAMILIES), sorted(families))
        row = families["delivered_shipping"]
        self.assertEqual(
            (row["base_pass"], row["base_n"], row["head_pass"], row["head_n"], row["delta"]),
            (0, 6, 6, 6, 6),
            row,
        )
        for name, row in families.items():
            self.assertEqual(row["delta"], row["head_pass"] - row["base_pass"], f"{name}.delta")
            self.assertEqual(
                (row["base_n"], row["head_n"]), (BASELINE_FAMILIES[name][0], BASELINE_FAMILIES[name][0]),
                f"{name} n",
            )

    def test_attribution(self) -> None:
        attribution = self.diff()["attribution"]
        for side in ("base", "head", "delta"):
            self.assertIn(side, attribution)
        base = {k: v for k, v in attribution["base"].items() if v}
        head = {k: v for k, v in attribution["head"].items() if v}
        self.assertEqual(base, BASELINE_ATTRIBUTION, attribution["base"])
        self.assertEqual(sum(base.values()), ATTRIBUTION_TOTAL)
        self.assertEqual(head["tool_arg_error"], 10)
        self.assertEqual(sum(head.values()), 34)
        self.assertEqual(attribution["delta"]["tool_arg_error"], head["tool_arg_error"] - base["tool_arg_error"])
        for category, value in attribution["delta"].items():
            self.assertEqual(value, head.get(category, 0) - base.get(category, 0), f"{category} delta")

    def test_reverse_diff(self) -> None:
        delta = self.diff(base=FINAL, head=BASELINE)["delta"]
        self.assert_close(delta["pass_rate_pp"], (0.4138 - 0.7069) * 100, 0.2, "reverse pass_rate_pp")

    def test_delta_confidence_interval(self) -> None:
        delta = self.diff()["delta"]
        interval = delta.get("pass_rate_ci")
        self.assertIsInstance(interval, list, interval)
        self.assertEqual(len(interval), 2, interval)
        low, high = interval
        self.assertLess(low, delta["pass_rate_pp"], interval)
        self.assertGreater(high, delta["pass_rate_pp"], interval)

    def test_missing_param_422(self) -> None:
        response = self.get("/api/diff?base=" + BASELINE)
        self.assertEqual(response.status_code, 422, response.text[:200])
        response = self.get("/api/diff")
        self.assertEqual(response.status_code, 422, response.text[:200])

    def test_unknown_run_404(self) -> None:
        self.get_json(f"/api/diff?base=run_0000000000000000&head={FINAL}", expected=404)
        self.get_json(f"/api/diff?base={BASELINE}&head=run_0000000000000000", expected=404)


# --------------------------------------------------------------------------- #
# A12/A13/D2: errors
# --------------------------------------------------------------------------- #
ENV_CANDIDATES = (
    "TRIAGE_DB",
    "TRIAGE_DB_PATH",
    "TRIAGE_EVAL_DB",
    "TRIAGE_DATABASE",
    "EVAL_DB",
    "EVAL_DB_PATH",
    "DB_PATH",
)


class ContractErrorTests(ApiTestCase):
    def test_unknown_route_is_json_404(self) -> None:
        response = self.get("/api/does-not-exist")
        self.assertEqual(response.status_code, 404, response.text[:200])
        if "application/json" in response.headers.get("content-type", ""):
            self.assertIn("detail", response.json())

    def test_sql_injection_strings_are_inert(self) -> None:
        from urllib.parse import quote

        payloads = ["' OR '1'='1", "1;DROP TABLE runs;--", "run_9b1a3d5d0ef04831'--"]
        for payload in payloads:
            for url in (
                f"/api/runs/{quote(payload, safe='')}",
                f"/api/traces/{quote(payload, safe='')}",
                f"/api/runs/{quote(payload, safe='')}/report",
            ):
                response = self.get(url)
                self.assertIn(
                    response.status_code,
                    (400, 404, 422),
                    f"injection payload {payload!r} at {url} -> {response.status_code}",
                )
            response = self.get(f"/api/runs/{BASELINE}/traces?family={quote(payload, safe='')}")
            self.assertEqual(response.status_code, 200, response.text[:200])
            self.assertEqual(response.json()["total"], 0, "family filter must be bound, not concatenated")
        self.assertEqual(self.get_json("/api/health").get("runs"), 4, "database must still be intact")

    def _build_missing_db_app(self):
        """Try to build an app whose DB points at a path that does not exist."""
        missing = Path(tempfile.mkdtemp(prefix="triage-missing-db-")) / "no-such-eval.db"
        self.assertFalse(missing.exists())

        module = importlib.import_module("server.app")
        for factory_name in ("create_app", "make_app", "build_app"):
            factory = getattr(module, factory_name, None)
            if not callable(factory):
                continue
            try:
                signature = inspect.signature(factory)
            except (TypeError, ValueError):
                continue
            for param in ("db_path", "path", "db", "database", "db_file"):
                if param in signature.parameters:
                    try:
                        return factory(**{param: str(missing)}), f"{factory_name}({param}=...)", None
                    except Exception:
                        continue

        for env_name in ENV_CANDIDATES:
            previous = os.environ.get(env_name)
            os.environ[env_name] = str(missing)
            try:
                for name in [n for n in list(sys.modules) if n == "server" or n.startswith("server.")]:
                    sys.modules.pop(name, None)
                fresh = importlib.import_module("server.app")
                app = _app_from_module(fresh, missing)
            except Exception:
                app = None
                if previous is None:
                    os.environ.pop(env_name, None)
                else:
                    os.environ[env_name] = previous
                continue

            def cleanup(env_name=env_name, previous=previous):
                if previous is None:
                    os.environ.pop(env_name, None)
                else:
                    os.environ[env_name] = previous
                for name in [n for n in list(sys.modules) if n == "server" or n.startswith("server.")]:
                    sys.modules.pop(name, None)
                try:
                    importlib.import_module("server.app")
                except Exception:
                    pass

            return app, f"env {env_name} + reload", cleanup

        return None, "no recognised factory parameter or environment variable", None

    def test_missing_db_returns_503(self) -> None:
        app, how, cleanup = self._build_missing_db_app()
        if app is None:
            self.skipTest(
                "cannot point server.app at a missing DB: "
                f"{how} (neither create_app(db_path=...) nor a known env var; "
                "recorded as unverified in qa/REPORT.md)"
            )
        try:
            with TestClient(app) as client:
                response = client.get("/api/runs")
                if response.status_code == 200:
                    runs = response.json().get("runs")
                    if isinstance(runs, list) and len(runs) == 4:
                        self.skipTest(
                            f"app ignored the redirect ({how}); still reading data/eval.db"
                        )
                self.assertEqual(
                    response.status_code,
                    503,
                    f"missing DB via {how} -> {response.status_code}, body={response.text[:300]!r} "
                    "(contract §6.4: readable error, not a white screen / 500)",
                )
                detail = response.json().get("detail")
                self.assertIsInstance(detail, str)
                self.assertTrue(detail.strip(), "503 detail must explain the missing DB")
                health = client.get("/api/health")
                self.assertIn(health.status_code, (200, 503), health.text[:200])
                self.assertNotIn("Traceback", health.text)
        finally:
            if cleanup is not None:
                cleanup()


# --------------------------------------------------------------------------- #
# C3/C4: read-only
# --------------------------------------------------------------------------- #
READ_ONLY_ENDPOINTS = (
    "/api/health",
    "/api/runs?limit=50",
    f"/api/runs/{BASELINE}",
    f"/api/runs/{FINAL}",
    f"/api/runs/{BASELINE}/traces",
    f"/api/runs/{BASELINE}/traces?status=fail&limit=5",
    f"/api/runs/{BASELINE}/traces?family=simple_full&offset=2&limit=3",
    f"/api/traces/{FAIL_TRACE}",
    f"/api/traces/{PASS_TRACE}",
    f"/api/runs/{BASELINE}/report",
    f"/api/runs/{FINAL}/report",
    f"/api/diff?base={BASELINE}&head={FINAL}",
    "/api/runs/run_0000000000000000",
    "/api/traces/tr_0000000000000000",
    "/api/runs/run_0000000000000000/report",
)


class ReadOnlyTests(ApiTestCase):
    def test_get_requests_do_not_mutate_db(self) -> None:
        before = db_fingerprint()
        for url in READ_ONLY_ENDPOINTS:
            self.client.get(url)
        after = db_fingerprint()
        self.assertEqual(before["size"], after["size"], "eval.db size changed after GET requests")
        self.assertEqual(before["mtime_ns"], after["mtime_ns"], "eval.db mtime changed after GET requests")
        self.assertEqual(before["sha256"], after["sha256"], "eval.db content hash changed after GET requests")
        self.assertEqual(before["counts"], after["counts"], "row counts changed after GET requests")
        self.assertEqual(before["ids"], after["ids"], "row id set changed after GET requests")
        self.assertEqual(before["journal_mode"], after["journal_mode"], "journal_mode changed")
        new_files = set(after["sidecars"]) - set(before["sidecars"]) - {"eval.db-wal", "eval.db-shm"}
        self.assertFalse(new_files, f"unexpected files under data/: {sorted(new_files)}")

    def test_responses_have_no_write_traces(self) -> None:
        for url in READ_ONLY_ENDPOINTS:
            response = self.client.get(url)
            body = response.text
            match = WRITE_SQL_RE.search(body)
            self.assertIsNone(
                match, f"GET {url} response contains write SQL: {match.group(0) if match else ''!r}"
            )
            if response.headers.get("content-type", "").startswith("application/json"):
                keys: set[str] = set()
                walk_json_keys(response.json(), keys)
                leaked = keys & WRITE_KEYS
                self.assertFalse(leaked, f"GET {url} response exposes write-ish keys: {sorted(leaked)}")


# --------------------------------------------------------------------------- #
# E: interactive playground
# --------------------------------------------------------------------------- #
class PlaygroundTests(ApiTestCase):
    def create(self, agent: str = "fix-3-completion") -> str:
        response = self.client.post("/api/playground/sessions", json={"agent": agent})
        self.assertEqual(response.status_code, 200, response.text[:300])
        body = response.json()
        self.assertIn("session_id", body)
        self.assertEqual(body["agent"], agent)
        self.assertIn("world_state", body)
        return body["session_id"]

    def chat(self, session_id: str, message: str) -> dict:
        response = self.client.post(
            f"/api/playground/sessions/{session_id}/messages", json={"message": message}
        )
        self.assertEqual(response.status_code, 200, response.text[:500])
        return response.json()

    def test_agents_catalog(self) -> None:
        body = self.get_json("/api/playground/agents")
        keys = {agent["key"] for agent in body["agents"]}
        self.assertEqual(keys, {"baseline", "fix-3-completion"})
        self.assertEqual(body["default"], "fix-3-completion")

    def test_fixed_agent_refunds_and_notifies(self) -> None:
        session_id = self.create()
        try:
            turn = self.chat(
                session_id,
                "客户 C1001 的订单 O3001 运输丢失了，请按政策退款并通知客户。",
            )
            self.assertEqual(turn["turn"], 1)
            self.assertIn("O3001", turn["answer"])
            self.assertGreaterEqual(len(turn["steps"]), 5)
            refunds = {row["order_id"] for row in turn["world_state"]["refunds"]}
            self.assertIn("O3001", refunds)
            kinds = {step["kind"] for step in turn["steps"]}
            self.assertIn("tool", kinds)
            self.assertIn("llm", kinds)
            self.assertEqual(len(turn["messages"]), 2)
        finally:
            self.client.delete(f"/api/playground/sessions/{session_id}")

    def test_baseline_over_refunds(self) -> None:
        session_id = self.create("baseline")
        try:
            turn = self.chat(
                session_id, "客户 C1002 的订单 O3002 已签收但有瑕疵，要求退款。"
            )
            amounts = {
                row["order_id"]: row["amount"] for row in turn["world_state"]["refunds"]
            }
            self.assertEqual(amounts.get("O3002"), 259.0, "baseline ignores the shipping policy")
        finally:
            self.client.delete(f"/api/playground/sessions/{session_id}")

    def test_multi_turn_keeps_world(self) -> None:
        session_id = self.create()
        try:
            self.chat(session_id, "客户 C1001 的订单 O3001 运输丢失了，请退款。")
            second = self.chat(session_id, "再帮客户 C1005 的订单 O3005 退款。")
            self.assertEqual(second["turn"], 2)
            refunds = {row["order_id"] for row in second["world_state"]["refunds"]}
            self.assertTrue({"O3001", "O3005"} <= refunds, refunds)
            self.assertEqual(len(second["messages"]), 4)
        finally:
            self.client.delete(f"/api/playground/sessions/{session_id}")

    def test_delete_and_unknown_session(self) -> None:
        session_id = self.create()
        deleted = self.client.delete(f"/api/playground/sessions/{session_id}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get(f"/api/playground/sessions/{session_id}").status_code, 404)
        response = self.client.post(
            "/api/playground/sessions/s_missing/messages", json={"message": "hi"}
        )
        self.assertEqual(response.status_code, 404)

    def test_empty_message_rejected(self) -> None:
        session_id = self.create()
        try:
            response = self.client.post(
                f"/api/playground/sessions/{session_id}/messages", json={"message": ""}
            )
            self.assertEqual(response.status_code, 422, response.text[:200])
        finally:
            self.client.delete(f"/api/playground/sessions/{session_id}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

import { Link, useParams } from "react-router-dom";
import type { TraceDetail } from "../api/types";
import { SpanTree } from "../components/SpanTree";
import { JsonBlock } from "../components/JsonBlock";
import { StatusBadge } from "../components/StatusBadge";
import { ErrorState, Loading } from "../components/States";
import { useApi } from "../hooks/useApi";

export function TracePage() {
  const { runId, traceId } = useParams();
  const { data, loading, error, reload } = useApi<TraceDetail>(
    runId && traceId ? `/traces/${traceId}` : null,
  );

  if (loading) return <Loading label="加载 trace…" />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!data) return null;

  const { trace, case: task, spans, scores, attribution } = data;

  return (
    <div className="page">
      <nav className="breadcrumb" aria-label="breadcrumb">
        <Link to="/runs">runs</Link>
        <span>/</span>
        <Link to={`/runs/${runId}`}>{runId?.slice(0, 12)}…</Link>
        <span>/</span>
        <code>{trace.case_id}</code>
      </nav>

      <div className="page-head">
        <div>
          <h1>
            <code>{trace.case_id}</code>
          </h1>
          <p className="sub">
            {task?.family ?? "unknown family"} · {task?.difficulty ?? "—"} ·{" "}
            {trace.steps} steps · {trace.latency_ms} ms
          </p>
        </div>
        <StatusBadge status={trace.status} />
      </div>

      {task ? (
        <section className="panel goal-panel">
          <h2>任务目标</h2>
          <p className="goal">{task.goal}</p>
          <div className="tag-row">
            {task.gold_steps.map((step) => (
              <span key={step} className="tag">
                {step}
              </span>
            ))}
          </div>
        </section>
      ) : null}

      <section className={`panel attr-callout attr-${attribution.category}`}>
        <div className="panel-head">
          <h2>归因</h2>
          <code>{attribution.category}</code>
        </div>
        <p>{attribution.evidence}</p>
      </section>

      <div className="trace-grid">
        <section className="panel">
          <div className="panel-head">
            <h2>Span 树</h2>
            <span className="hint">{spans.length} 个根 span</span>
          </div>
          <SpanTree spans={spans} />
        </section>

        <div className="trace-side">
          <section className="panel">
            <div className="panel-head">
              <h2>最终输出</h2>
            </div>
            <p className="final-output">{trace.final_output || "（空）"}</p>
          </section>

          <section className="panel">
            <div className="panel-head">
              <h2>评分</h2>
            </div>
            <table className="table score-table">
              <thead>
                <tr>
                  <th>scorer</th>
                  <th className="num">value</th>
                  <th>rationale</th>
                </tr>
              </thead>
              <tbody>
                {scores.length === 0 ? (
                  <tr>
                    <td colSpan={3} className="muted">
                      没有评分记录。
                    </td>
                  </tr>
                ) : (
                  scores.map((score, index) => (
                    <tr key={`${score.scorer}-${index}`}>
                      <td>
                        <code>{score.scorer}</code>
                      </td>
                      <td className={`num ${score.value >= 1 ? "text-pass" : "text-fail"}`}>
                        {score.value.toFixed(1)}
                      </td>
                      <td className="muted">{score.rationale ?? "—"}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </section>

          <section className="panel">
            <div className="panel-head">
              <h2>世界状态</h2>
            </div>
            <JsonBlock value={trace.world_state} maxHeight={280} />
          </section>
        </div>
      </div>
    </div>
  );
}

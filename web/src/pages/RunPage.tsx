import { Link, useParams } from "react-router-dom";
import type { RunDetail, RunSummary } from "../api/types";
import { AttributionBars, categoryLabel } from "../components/AttributionBars";
import { FamilyTable } from "../components/FamilyTable";
import { MetricCard } from "../components/MetricCard";
import { StatusBadge } from "../components/StatusBadge";
import { ErrorState, Loading } from "../components/States";
import { TraceTable } from "../components/TraceTable";
import { useApi } from "../hooks/useApi";

function pct(value: number, digits = 1): string {
  return `${(value * 100).toFixed(digits)}%`;
}

function CalibrationCard({ detail }: { detail: RunDetail }) {
  if (!detail.judge) {
    return (
      <section className="panel">
        <div className="panel-head">
          <h2>Judge 校准</h2>
          <span className="hint">未运行</span>
        </div>
        <p className="muted">
          该 run 没有 calibration 文件。运行
          <code> python -m evalharness calibrate --run {detail.run.id} </code>
          后可查看 κ。
        </p>
      </section>
    );
  }

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Judge 校准</h2>
        <span className="hint">100 条分层抽样</span>
      </div>
      <table className="table judge-table">
        <thead>
          <tr>
            <th>judge</th>
            <th className="num">κ</th>
            <th className="num">准确率</th>
            <th className="num">自一致</th>
            <th className="num">位置翻转</th>
            <th>结论</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(detail.judge.versions).map(([version, stats]) => (
            <tr key={version}>
              <td>
                <code>{version}</code>
              </td>
              <td className={`num strong ${stats.usable ? "text-pass" : "text-fail"}`}>
                {stats.kappa.toFixed(3)}
              </td>
              <td className="num">{pct(stats.accuracy)}</td>
              <td className="num">{pct(stats.self_consistency)}</td>
              <td className="num">{pct(stats.position_flip_rate)}</td>
              <td>
                <span className={`verdict ${stats.usable ? "verdict-ok" : "verdict-bad"}`}>
                  {stats.usable ? "可用" : "不可用"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="footnote">
        κ &lt; 0.6 判为不可用；judge 只作文本质量的次要维度，不影响 pass@1。
      </p>
    </section>
  );
}

export function RunPage() {
  const { runId } = useParams();
  const detail = useApi<RunDetail>(runId ? `/runs/${runId}` : null);
  const runs = useApi<{ runs: RunSummary[] }>("/runs");

  if (detail.loading) return <Loading label="加载 run…" />;
  if (detail.error) return <ErrorState message={detail.error} onRetry={detail.reload} />;
  if (!detail.data) return null;

  const { run, metrics, families, attribution } = detail.data;
  const ordered = runs.data?.runs ?? [];
  const index = ordered.findIndex((item) => item.id === run.id);
  const previous = index >= 0 ? ordered[index + 1] : undefined;

  return (
    <div className="page">
      <nav className="breadcrumb" aria-label="breadcrumb">
        <Link to="/runs">runs</Link>
        <span>/</span>
        <span>{run.agent_key}</span>
        <span>/</span>
        <code>{run.id}</code>
      </nav>

      <div className="page-head">
        <div>
          <h1>{run.agent_key}</h1>
          <p className="sub">
            <code>{run.id}</code> · {run.dataset_version} · {run.model}
          </p>
        </div>
        <div className="head-actions">
          <StatusBadge status={run.status} />
          <Link className="btn" to={`/reports/${run.id}`}>
            报告
          </Link>
          {previous ? (
            <Link className="btn" to={`/diff?base=${previous.id}&head=${run.id}`}>
              对比上一版
            </Link>
          ) : null}
        </div>
      </div>

      <div className="metric-grid">
        <MetricCard
          label="pass@1"
          value={pct(metrics.pass_rate)}
          hint={`${metrics.n_pass}/${metrics.n} · 95% CI ${pct(metrics.pass_rate_ci[0])}–${pct(metrics.pass_rate_ci[1])}`}
          tone={metrics.pass_rate >= 0.7 ? "pass" : metrics.pass_rate < 0.5 ? "fail" : "warn"}
        />
        <MetricCard label="平均步数" value={metrics.avg_steps.toFixed(2)} hint="LLM 调用次数" />
        <MetricCard
          label="tokens / task"
          value={Math.round(metrics.tokens_per_task).toLocaleString()}
          hint="输入 + 输出"
        />
        <MetricCard label="成本 / task" value={`$${metrics.cost_per_task.toFixed(6)}`} />
        <MetricCard label="p95 延迟" value={`${metrics.p95_latency_ms} ms`} />
        <MetricCard
          label="工具错误率"
          value={pct(metrics.tool_error_rate)}
          hint={`异常 ${metrics.n_error}`}
          tone={metrics.tool_error_rate > 0.1 ? "warn" : "default"}
        />
      </div>

      <div className="two-col">
        <section className="panel">
          <div className="panel-head">
            <h2>失败归因</h2>
            <span className="hint">{attribution.total} 条失败</span>
          </div>
          <AttributionBars counts={attribution.counts} total={attribution.total} />
          {attribution.total > 0 ? (
            <p className="footnote">
              规则按优先级判定：loop → context_overflow → format_error → ignored_result →
              tool_arg_error → wrong_tool → premature_stop。
            </p>
          ) : null}
        </section>

        <CalibrationCard detail={detail.data} />
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2>分族通过率</h2>
          <span className="hint">{families.length} 个任务族</span>
        </div>
        <FamilyTable families={families} />
      </section>

      <TraceTable runId={run.id} families={families.map((item) => item.family)} />

      <p className="footnote">
        归因类别：{Object.keys(attribution.counts).map(categoryLabel).join("、") || "无失败"}。
      </p>
    </div>
  );
}

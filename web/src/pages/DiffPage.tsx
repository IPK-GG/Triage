import { useSearchParams } from "react-router-dom";
import type { CountMap, DiffResponse, RunSummary } from "../api/types";
import { AttributionBars, categoryLabel } from "../components/AttributionBars";
import { ErrorState, Loading } from "../components/States";
import { useApi } from "../hooks/useApi";

function pct(value: number, digits = 1): string {
  return `${(value * 100).toFixed(digits)}%`;
}

function signed(value: number, digits = 1, suffix = ""): string {
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(digits)}${suffix}`;
}

function deltaTone(value: number, higherIsBetter = true): string {
  if (value === 0) return "delta-flat";
  const good = higherIsBetter ? value > 0 : value < 0;
  return good ? "delta-good" : "delta-bad";
}

function DeltaList({ base, head }: { base: CountMap; head: CountMap }) {
  const keys = [
    ...new Set([...Object.keys(base), ...Object.keys(head)]),
  ].sort((a, b) => (head[b] ?? 0) - (head[a] ?? 0));
  return (
    <table className="table delta-table">
      <thead>
        <tr>
          <th>类别</th>
          <th className="num">base</th>
          <th className="num">head</th>
          <th className="num">Δ</th>
        </tr>
      </thead>
      <tbody>
        {keys.map((key) => {
          const before = base[key] ?? 0;
          const after = head[key] ?? 0;
          return (
            <tr key={key}>
              <td>{categoryLabel(key)}</td>
              <td className="num">{before}</td>
              <td className="num">{after}</td>
              <td className={`num ${deltaTone(after - before, false)}`}>{signed(after - before, 0)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function DiffPage() {
  const [params, setParams] = useSearchParams();
  const runs = useApi<{ runs: RunSummary[] }>("/runs");

  const ordered = runs.data?.runs ?? [];
  const fallbackBase = ordered.length > 0 ? ordered[ordered.length - 1].id : "";
  const fallbackHead = ordered.length > 0 ? ordered[0].id : "";
  const base = params.get("base") ?? fallbackBase;
  const head = params.get("head") ?? fallbackHead;
  const diff = useApi<DiffResponse>(base && head ? `/diff?base=${base}&head=${head}` : null);

  const update = (nextBase: string, nextHead: string) => {
    setParams({ base: nextBase, head: nextHead });
  };

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Run 对比</h1>
          <p className="sub">同一数据集下两次 run 的通过率、成本、延迟与失败结构变化。</p>
        </div>
      </div>

      {runs.error ? <ErrorState message={runs.error} onRetry={runs.reload} /> : null}

      <section className="panel diff-picker">
        <label>
          base
          <select
            value={base}
            onChange={(event) => update(event.target.value, head)}
            aria-label="选择 base run"
          >
            {ordered.map((run) => (
              <option key={run.id} value={run.id}>
                {run.agent_key} · {run.id.slice(0, 12)} · {pct(run.pass_rate)}
              </option>
            ))}
          </select>
        </label>
        <span className="arrow">→</span>
        <label>
          head
          <select
            value={head}
            onChange={(event) => update(base, event.target.value)}
            aria-label="选择 head run"
          >
            {ordered.map((run) => (
              <option key={run.id} value={run.id}>
                {run.agent_key} · {run.id.slice(0, 12)} · {pct(run.pass_rate)}
              </option>
            ))}
          </select>
        </label>
      </section>

      {diff.loading ? <Loading label="计算 diff…" /> : null}
      {diff.error ? <ErrorState message={diff.error} onRetry={diff.reload} /> : null}

      {diff.data ? (
        <>
          <div className="metric-grid">
            <div className="metric">
              <div className="metric-label">pass@1</div>
              <div className={`metric-value ${deltaTone(diff.data.delta.pass_rate_pp)}`}>
                {diff.data.base.pass_rate !== diff.data.head.pass_rate
                  ? `${pct(diff.data.base.pass_rate)} → ${pct(diff.data.head.pass_rate)}`
                  : pct(diff.data.head.pass_rate)}
              </div>
              <div className={`metric-hint ${deltaTone(diff.data.delta.pass_rate_pp)}`}>
                {signed(diff.data.delta.pass_rate_pp, 1, " pp")}
                {" · 95% CI "}
                {signed(diff.data.delta.pass_rate_ci[0], 1)}
                {"–"}
                {signed(diff.data.delta.pass_rate_ci[1], 1)}
              </div>
            </div>
            <div className="metric">
              <div className="metric-label">平均步数</div>
              <div className="metric-value">{diff.data.head.avg_steps.toFixed(2)}</div>
              <div className={`metric-hint ${deltaTone(diff.data.delta.avg_steps, false)}`}>
                {signed(diff.data.delta.avg_steps, 2)}
              </div>
            </div>
            <div className="metric">
              <div className="metric-label">tokens / task</div>
              <div className="metric-value">
                {Math.round(diff.data.head.tokens_per_task).toLocaleString()}
              </div>
              <div className={`metric-hint ${deltaTone(diff.data.delta.tokens_per_task, false)}`}>
                {signed(diff.data.delta.tokens_per_task, 0)}
              </div>
            </div>
            <div className="metric">
              <div className="metric-label">成本 / task</div>
              <div className="metric-value">${diff.data.head.cost_per_task.toFixed(6)}</div>
              <div className={`metric-hint ${deltaTone(diff.data.delta.cost_per_task, false)}`}>
                {signed(diff.data.delta.cost_per_task, 6)}
              </div>
            </div>
            <div className="metric">
              <div className="metric-label">p95 延迟</div>
              <div className="metric-value">{diff.data.head.p95_latency_ms} ms</div>
              <div className={`metric-hint ${deltaTone(diff.data.delta.p95_latency_ms, false)}`}>
                {signed(diff.data.delta.p95_latency_ms, 0, " ms")}
              </div>
            </div>
            <div className="metric">
              <div className="metric-label">工具错误率</div>
              <div className="metric-value">{pct(diff.data.head.tool_error_rate)}</div>
              <div className={`metric-hint ${deltaTone(diff.data.delta.tool_error_rate_pp, false)}`}>
                {signed(diff.data.delta.tool_error_rate_pp, 1, " pp")}
              </div>
            </div>
          </div>

          <section className="panel">
            <div className="panel-head">
              <h2>分族变化</h2>
              <span className="hint">
                {diff.data.base.agent_version} → {diff.data.head.agent_version}
              </span>
            </div>
            <table className="table family-table">
              <thead>
                <tr>
                  <th>family</th>
                  <th className="num">base</th>
                  <th className="num">head</th>
                  <th className="num">Δ</th>
                </tr>
              </thead>
              <tbody>
                {diff.data.families.map((family) => (
                  <tr key={family.family}>
                    <td>
                      <code>{family.family}</code>
                    </td>
                    <td className="num">
                      {family.base_pass}/{family.base_n}
                    </td>
                    <td className="num">
                      {family.head_pass}/{family.head_n}
                    </td>
                    <td className={`num ${deltaTone(family.delta)}`}>{signed(family.delta, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <div className="two-col">
            <section className="panel">
              <div className="panel-head">
                <h2>归因 · base</h2>
                <span className="hint">{diff.data.base.agent_version}</span>
              </div>
              <AttributionBars
                counts={diff.data.attribution.base}
                total={Object.values(diff.data.attribution.base).reduce((a, b) => a + b, 0)}
              />
            </section>
            <section className="panel">
              <div className="panel-head">
                <h2>归因 · head</h2>
                <span className="hint">{diff.data.head.agent_version}</span>
              </div>
              <AttributionBars
                counts={diff.data.attribution.head}
                total={Object.values(diff.data.attribution.head).reduce((a, b) => a + b, 0)}
              />
            </section>
          </div>

          <section className="panel">
            <div className="panel-head">
              <h2>归因变化</h2>
            </div>
            <DeltaList base={diff.data.attribution.base} head={diff.data.attribution.head} />
          </section>
        </>
      ) : null}
    </div>
  );
}

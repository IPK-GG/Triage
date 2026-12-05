import { Link, useNavigate } from "react-router-dom";
import type { RunSummary } from "../api/types";
import { useApi } from "../hooks/useApi";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState, ErrorState, Loading } from "../components/States";

function percent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

function shortDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

export function RunsPage() {
  const { data, loading, error, reload } = useApi<{ runs: RunSummary[] }>("/runs");
  const navigate = useNavigate();

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>评测运行</h1>
          <p className="sub">选择一个 run 查看指标、失败归因、trace 与报告。</p>
        </div>
        <span className="hint">数据源：data/eval.db · 只读</span>
      </div>

      {loading ? <Loading label="加载 runs…" /> : null}
      {error ? <ErrorState message={error} onRetry={reload} /> : null}
      {data && data.runs.length === 0 ? (
        <EmptyState
          title="还没有评测数据"
          hint="先在仓库根目录运行 python -m evalharness ladder --mode replay。"
        />
      ) : null}

      {data && data.runs.length > 0 ? (
        <div className="panel">
          <table className="table runs-table">
            <thead>
              <tr>
                <th>run</th>
                <th>agent</th>
                <th>dataset</th>
                <th className="num">pass@1</th>
                <th className="num">n</th>
                <th>status</th>
                <th>created</th>
              </tr>
            </thead>
            <tbody>
              {data.runs.map((run) => (
                <tr
                  key={run.id}
                  className="clickable"
                  tabIndex={0}
                  onClick={() => navigate(`/runs/${run.id}`)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      navigate(`/runs/${run.id}`);
                    }
                  }}
                >
                  <td>
                    <Link to={`/runs/${run.id}`} className="run-link">
                      <code>{run.id}</code>
                    </Link>
                  </td>
                  <td>{run.agent_key}</td>
                  <td>
                    <code>{run.dataset_version}</code>
                  </td>
                  <td className="num strong">{percent(run.pass_rate)}</td>
                  <td className="num">{run.n_traces}</td>
                  <td>
                    <StatusBadge status={run.status} />
                  </td>
                  <td className="muted">{shortDate(run.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}

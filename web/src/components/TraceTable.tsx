import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { TraceItem, TraceList } from "../api/types";
import { useApi } from "../hooks/useApi";
import { StatusBadge } from "./StatusBadge";
import { EmptyState, ErrorState, Loading } from "./States";

const FILTERS = [
  { key: "all", label: "全部" },
  { key: "pass", label: "pass" },
  { key: "fail", label: "fail" },
  { key: "error", label: "error" },
] as const;

function tokenTotal(trace: TraceItem): number {
  return trace.in_tokens + trace.out_tokens;
}

export function TraceTable({ runId, families = [] }: { runId: string; families?: string[] }) {
  const [filter, setFilter] = useState<string>("all");
  const [family, setFamily] = useState<string>("all");
  const navigate = useNavigate();
  const params = new URLSearchParams({ limit: "200" });
  if (filter !== "all") params.set("status", filter);
  if (family !== "all") params.set("family", family);
  const { data, loading, error, reload } = useApi<TraceList>(
    `/runs/${runId}/traces?${params.toString()}`,
  );

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Traces</h2>
        <div className="filters" role="group" aria-label="筛选">
          {FILTERS.map((item) => (
            <button
              key={item.key}
              type="button"
              className={`chip ${filter === item.key ? "chip-active" : ""}`}
              onClick={() => setFilter(item.key)}
            >
              {item.label}
            </button>
          ))}
          <select
            className="chip chip-select"
            value={family}
            onChange={(event) => setFamily(event.target.value)}
            aria-label="按任务族筛选"
          >
            <option value="all">全部族</option>
            {families.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading ? <Loading label="加载 traces…" /> : null}
      {error ? <ErrorState message={error} onRetry={reload} /> : null}
      {data && data.traces.length === 0 ? (
        <EmptyState title="没有匹配的 trace" hint="换一个状态筛选试试。" />
      ) : null}

      {data && data.traces.length > 0 ? (
        <table className="table trace-table">
          <thead>
            <tr>
              <th>case</th>
              <th>family</th>
              <th>status</th>
              <th className="num">steps</th>
              <th className="num">tokens</th>
              <th className="num">cost</th>
              <th className="num">latency</th>
              <th>final output</th>
            </tr>
          </thead>
          <tbody>
            {data.traces.map((trace) => (
              <tr
                key={trace.id}
                className="clickable"
                tabIndex={0}
                onClick={() => navigate(`/runs/${runId}/traces/${trace.id}`)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") navigate(`/runs/${runId}/traces/${trace.id}`);
                }}
              >
                <td>
                  <code>{trace.case_id}</code>
                </td>
                <td>{trace.family ?? "—"}</td>
                <td>
                  <StatusBadge status={trace.status} />
                </td>
                <td className="num">{trace.steps}</td>
                <td className="num">{tokenTotal(trace).toLocaleString()}</td>
                <td className="num">${trace.cost_usd.toFixed(6)}</td>
                <td className="num">{trace.latency_ms} ms</td>
                <td className="preview">{trace.final_output_preview}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}

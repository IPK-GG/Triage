import { marked } from "marked";
import { Link, useParams } from "react-router-dom";
import type { ReportResponse } from "../api/types";
import { ErrorState, Loading } from "../components/States";
import { useApi } from "../hooks/useApi";

export function ReportPage() {
  const { runId } = useParams();
  const { data, loading, error, reload } = useApi<ReportResponse>(
    runId ? `/runs/${runId}/report` : null,
  );

  if (loading) return <Loading label="加载报告…" />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!data) return null;

  const html = data.markdown
    ? (marked.parse(data.markdown, { async: false }) as string)
    : "<p>本次 run 没有生成 Markdown 报告。</p>";

  return (
    <div className="page">
      <nav className="breadcrumb" aria-label="breadcrumb">
        <Link to="/runs">runs</Link>
        <span>/</span>
        <Link to={`/runs/${data.run_id}`}>{data.run_id.slice(0, 12)}…</Link>
        <span>/</span>
        <span>report</span>
      </nav>
      <div className="page-head">
        <div>
          <h1>评测报告</h1>
          <p className="sub">
            <code>{data.run_id}</code> · 由 evalharness.report 生成
          </p>
        </div>
      </div>
      <article className="markdown" dangerouslySetInnerHTML={{ __html: html }} />
    </div>
  );
}

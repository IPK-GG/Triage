import { Link, useLocation } from "react-router-dom";
import { useApi } from "../hooks/useApi";
import type { Health } from "../api/types";

export function TopBar() {
  const health = useApi<Health>("/health");
  const location = useLocation();

  return (
    <header className="topbar">
      <Link to="/runs" className="brand">
        <span className="brand-mark" aria-hidden="true">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
            <rect x="1" y="2" width="14" height="3" rx="1" fill="currentColor" />
            <rect x="1" y="6.5" width="9" height="3" rx="1" fill="currentColor" opacity="0.75" />
            <rect x="1" y="11" width="5" height="3" rx="1" fill="currentColor" opacity="0.5" />
          </svg>
        </span>
        <span className="brand-name">Triage</span>
        <span className="brand-sub">Eval Console</span>
      </Link>
      <nav className="crumb" aria-label="breadcrumb">
        <span className="crumb-path">{location.pathname}</span>
      </nav>
      <div className="topbar-right">
        <span className="readonly-pill">只读</span>
        <span className={`health ${health.error ? "health-bad" : "health-ok"}`}>
          <span className="dot" aria-hidden="true" />
          {health.error ? "DB 不可用" : health.data ? `${health.data.runs} runs` : "连接中"}
        </span>
      </div>
    </header>
  );
}

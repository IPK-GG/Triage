import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { TopBar } from "./components/TopBar";
import { DiffPage } from "./pages/DiffPage";
import { PlaygroundPage } from "./pages/PlaygroundPage";
import { ReportPage } from "./pages/ReportPage";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { TracePage } from "./pages/TracePage";

export function App() {
  return (
    <BrowserRouter>
      <TopBar />
      <main className="shell">
        <Routes>
          <Route path="/" element={<Navigate to="/runs" replace />} />
          <Route path="/runs" element={<RunsPage />} />
          <Route path="/playground" element={<PlaygroundPage />} />
          <Route path="/runs/:runId" element={<RunPage />} />
          <Route path="/runs/:runId/traces/:traceId" element={<TracePage />} />
          <Route path="/diff" element={<DiffPage />} />
          <Route path="/reports/:runId" element={<ReportPage />} />
          <Route path="*" element={<Navigate to="/runs" replace />} />
        </Routes>
      </main>
    </BrowserRouter>
  );
}

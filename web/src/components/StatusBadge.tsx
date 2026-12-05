const LABELS: Record<string, string> = {
  pass: "pass",
  fail: "fail",
  error: "error",
  completed: "completed",
  running: "running",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`badge badge-${status}`} title={status}>
      <span className="badge-dot" aria-hidden="true" />
      {LABELS[status] ?? status}
    </span>
  );
}

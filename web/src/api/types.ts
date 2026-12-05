export interface RunSummary {
  id: string;
  created_at: string;
  agent_version: string;
  agent_key: string;
  dataset_version: string;
  model: string;
  status: string;
  n_traces: number;
  n_pass: number;
  pass_rate: number;
  config_hash: string;
  git_sha: string | null;
}

export interface Metrics {
  n: number;
  n_pass: number;
  n_fail: number;
  n_error: number;
  pass_rate: number;
  avg_steps: number;
  tokens_per_task: number;
  cost_per_task: number;
  total_cost: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  tool_error_rate: number;
}

export interface FamilyStat {
  family: string;
  n: number;
  pass: number;
  pass_rate: number;
}

export type CountMap = Record<string, number>;

export interface CalibrationVersion {
  kappa: number;
  accuracy: number;
  self_consistency: number;
  position_flip_rate: number;
  usable: boolean;
  n: number;
}

export interface Calibration {
  run_id: string;
  versions: Record<string, CalibrationVersion>;
}

export interface RunDetail {
  run: RunSummary;
  metrics: Metrics;
  families: FamilyStat[];
  attribution: { total: number; counts: CountMap };
  judge: Calibration | null;
}

export interface TraceItem {
  id: string;
  case_id: string;
  family: string | null;
  status: string;
  steps: number;
  in_tokens: number;
  out_tokens: number;
  cost_usd: number;
  latency_ms: number;
  final_output_preview: string;
}

export interface TraceList {
  total: number;
  traces: TraceItem[];
}

export interface TraceRow {
  id: string;
  run_id: string;
  case_id: string;
  status: string;
  steps: number;
  in_tokens: number;
  out_tokens: number;
  cost_usd: number;
  latency_ms: number;
  final_output: string;
  world_state: unknown;
}

export interface SpanNode {
  id: string;
  parent_id: string | null;
  kind: string;
  name: string;
  started_at: string;
  ended_at: string | null;
  status: string;
  error: string | null;
  duration_ms: number | null;
  attributes: Record<string, unknown>;
  children: SpanNode[];
}

export interface ScoreRow {
  scorer: string;
  value: number;
  rationale: string | null;
  judge_model: string | null;
}

export interface CaseInfo {
  id: string;
  goal: string;
  family: string;
  difficulty: string;
  gold_steps: string[];
  must_contain: string[];
  must_not_contain: string[];
}

export interface TraceAttribution {
  category: string;
  evidence: string;
  details?: unknown;
}

export interface TraceDetail {
  trace: TraceRow;
  case: CaseInfo | null;
  spans: SpanNode[];
  scores: ScoreRow[];
  attribution: TraceAttribution;
}

export interface DiffSide {
  id: string;
  agent_version: string;
  pass_rate: number;
  avg_steps: number;
  tokens_per_task: number;
  cost_per_task: number;
  p95_latency_ms: number;
  tool_error_rate: number;
}

export interface DiffFamily {
  family: string;
  base_pass: number;
  base_n: number;
  head_pass: number;
  head_n: number;
  delta: number;
}

export interface DiffResponse {
  base: DiffSide;
  head: DiffSide;
  delta: {
    pass_rate_pp: number;
    avg_steps: number;
    tokens_per_task: number;
    cost_per_task: number;
    p95_latency_ms: number;
    tool_error_rate_pp: number;
  };
  families: DiffFamily[];
  attribution: { base: CountMap; head: CountMap; delta: CountMap };
}

export interface Health {
  status: string;
  db: string;
  runs: number;
}

export interface ReportResponse {
  run_id: string;
  markdown: string;
}

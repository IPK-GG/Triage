-- eval-harness storage schema (SQLite, WAL).
-- Kept in one file so the data model is reviewable in isolation.

CREATE TABLE IF NOT EXISTS runs (
  id              TEXT PRIMARY KEY,
  created_at      TEXT NOT NULL,
  dataset_version TEXT NOT NULL,
  agent_version   TEXT NOT NULL,
  model           TEXT NOT NULL,
  config_hash     TEXT NOT NULL,
  git_sha         TEXT,
  status          TEXT NOT NULL,
  meta            TEXT
);

CREATE TABLE IF NOT EXISTS traces (
  id           TEXT PRIMARY KEY,
  run_id       TEXT NOT NULL REFERENCES runs(id),
  case_id      TEXT NOT NULL,
  status       TEXT NOT NULL,      -- pass / fail / error
  steps        INTEGER DEFAULT 0,
  in_tokens    INTEGER DEFAULT 0,
  out_tokens   INTEGER DEFAULT 0,
  cost_usd     REAL    DEFAULT 0,
  latency_ms   INTEGER DEFAULT 0,
  final_output TEXT,
  world_state  TEXT                -- JSON: environment snapshot after the task
);

CREATE TABLE IF NOT EXISTS spans (
  id         TEXT PRIMARY KEY,
  trace_id   TEXT NOT NULL REFERENCES traces(id),
  parent_id  TEXT,
  kind       TEXT NOT NULL,        -- llm / tool / guard / parse / final
  name       TEXT NOT NULL,
  started_at TEXT NOT NULL,
  ended_at   TEXT,
  attributes TEXT,                 -- JSON
  status     TEXT NOT NULL,        -- ok / error
  error      TEXT
);

CREATE TABLE IF NOT EXISTS scores (
  id          TEXT PRIMARY KEY,
  trace_id    TEXT NOT NULL REFERENCES traces(id),
  scorer      TEXT NOT NULL,
  value       REAL NOT NULL,
  rationale   TEXT,
  judge_model TEXT,
  human_label TEXT,                -- used by kappa calibration
  created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id);
CREATE INDEX IF NOT EXISTS idx_traces_run  ON traces(run_id);
CREATE INDEX IF NOT EXISTS idx_scores_trace ON scores(trace_id);

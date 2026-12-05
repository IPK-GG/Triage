-- Sandbox business database. Deliberately plain SQLite: the agent's world state
-- is the primary metric, so it must be inspectable with any SQL client.

CREATE TABLE customers (
  id         TEXT PRIMARY KEY,
  name       TEXT NOT NULL,
  email      TEXT NOT NULL,
  phone      TEXT,
  tier       TEXT NOT NULL DEFAULT 'standard',
  created_at TEXT NOT NULL
);

CREATE TABLE orders (
  id                 TEXT PRIMARY KEY,
  customer_id        TEXT NOT NULL,
  product            TEXT NOT NULL,
  status             TEXT NOT NULL,   -- shipped / delivered / lost / cancelled / refunded
  total              REAL NOT NULL,
  shipping           REAL NOT NULL DEFAULT 0,
  delivered_days_ago INTEGER NOT NULL DEFAULT 0,
  fail_first         INTEGER NOT NULL DEFAULT 0,  -- simulates a transient backend error
  attempts           INTEGER NOT NULL DEFAULT 0,
  created_at         TEXT NOT NULL
);

CREATE TABLE tickets (
  id         TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  order_id   TEXT,
  subject    TEXT NOT NULL,
  status     TEXT NOT NULL DEFAULT 'open',
  created_at TEXT NOT NULL
);

CREATE TABLE refunds (
  id         TEXT PRIMARY KEY,
  order_id   TEXT NOT NULL,
  ticket_id  TEXT,
  amount     REAL NOT NULL,
  reason     TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE emails (
  id          TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  subject     TEXT NOT NULL,
  body        TEXT NOT NULL,
  created_at  TEXT NOT NULL
);

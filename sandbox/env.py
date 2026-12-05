"""Per-case sandbox: a throw-away SQLite business database plus snapshots.

Each task gets an isolated file under sandbox_tmp/<run>/<case>/, built from the
customer fixture + the case's `setup` patch. Isolation is what makes concurrent
runs safe and diffs meaningful: no case can see another case's refunds.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .fixtures import CUSTOMERS

_SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
_TABLES = ("customers", "orders", "tickets", "refunds", "emails")
_COLUMNS = {
    "customers": ("id", "name", "email", "phone", "tier", "created_at"),
    "orders": (
        "id",
        "customer_id",
        "product",
        "status",
        "total",
        "shipping",
        "delivered_days_ago",
        "fail_first",
        "attempts",
        "created_at",
    ),
    "tickets": ("id", "customer_id", "order_id", "subject", "status", "created_at"),
    "refunds": ("id", "order_id", "ticket_id", "amount", "reason", "created_at"),
    "emails": ("id", "customer_id", "subject", "body", "created_at"),
}


class Sandbox:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._conn = sqlite3.connect(
            str(self.path), check_same_thread=False, timeout=10.0
        )
        self._conn.row_factory = sqlite3.Row

    # ------------------------------------------------------------------ build
    @classmethod
    def create(cls, directory: str | Path, setup: dict[str, Any] | None = None) -> "Sandbox":
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "world.db"
        if path.exists():
            path.unlink()
        conn = sqlite3.connect(str(path))
        try:
            conn.executescript(_SCHEMA)
            conn.executemany(
                "INSERT INTO customers (id, name, email, phone, tier, created_at) "
                "VALUES (?,?,?,?,?,?)",
                CUSTOMERS,
            )
            setup = setup or {}
            for table in _TABLES:
                for row in setup.get(table, []) or []:
                    _upsert(conn, table, row)
            for table, ids in (setup.get("delete") or {}).items():
                for row_id in ids:
                    conn.execute(f"DELETE FROM {table} WHERE id=?", (row_id,))
            conn.commit()
        finally:
            conn.close()
        return cls(path)

    # ------------------------------------------------------------------ query
    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        cur = self._conn.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]

    def query_one(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def execute(self, sql: str, params: tuple = ()) -> None:
        self._conn.execute(sql, params)
        self._conn.commit()

    def read_only_query(self, sql: str) -> list[dict[str, Any]]:
        """Run a user-supplied SELECT on a read-only connection."""
        statement = sql.strip().rstrip(";")
        lowered = statement.lower()
        if not lowered.startswith("select") and not lowered.startswith("with"):
            raise ValueError("only SELECT statements are allowed")
        if ";" in statement:
            raise ValueError("multiple statements are not allowed")
        uri = f"file:{self.path.as_posix()}?mode=ro"
        ro = sqlite3.connect(uri, uri=True, timeout=5.0)
        ro.row_factory = sqlite3.Row
        try:
            rows = ro.execute(statement).fetchmany(100)
            return [dict(r) for r in rows]
        finally:
            ro.close()

    # --------------------------------------------------------------- snapshot
    def snapshot(self) -> dict[str, Any]:
        return {
            "refunds": self.query(
                "SELECT order_id, ticket_id, amount FROM refunds ORDER BY id"
            ),
            "emails": self.query(
                "SELECT customer_id, subject FROM emails ORDER BY id"
            ),
            "tickets": self.query("SELECT id, status FROM tickets ORDER BY id"),
            "orders": self.query("SELECT id, status FROM orders ORDER BY id"),
        }

    def close(self) -> None:
        self._conn.close()


def build_case_dir(root: str | Path, run_id: str, case_id: str) -> Path:
    """Create an isolated case directory.

    Deliberately not tempfile.mkdtemp(): on Windows its explicit 0700 DACL does
    not include the sandbox token's SID, so the child process cannot create the
    database inside it. Plain mkdir inherits the workspace ACL and works.
    """
    base = Path(root) / run_id
    base.mkdir(parents=True, exist_ok=True)
    for _ in range(20):
        candidate = base / f"{case_id}-{uuid.uuid4().hex[:8]}"
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            continue
    raise RuntimeError(f"could not allocate case directory under {base}")


def remove_case_dir(path: str | Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _upsert(conn: sqlite3.Connection, table: str, row: dict[str, Any]) -> None:
    cols = [c for c in _COLUMNS[table] if c in row]
    placeholders = ",".join("?" for _ in cols)
    sql = f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({placeholders})"
    values = []
    for col in cols:
        value = row[col]
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)
        values.append(value)
    conn.execute(sql, tuple(values))

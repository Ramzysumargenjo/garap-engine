"""6. Memory/DB: tasks, history, playbooks, claims, PnL.

Default store is SQLite (zero setup). Set DATABASE_URL to a Postgres URL and
install the `postgres` extra to use Postgres; the schema mirrors it.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL,
  priority INTEGER NOT NULL, attempts INTEGER NOT NULL, payload TEXT NOT NULL,
  result TEXT, last_error TEXT, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS task_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  event TEXT NOT NULL, detail TEXT, ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS playbooks (
  id TEXT PRIMARY KEY, project TEXT NOT NULL, steps TEXT NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, wallet TEXT NOT NULL,
  asset TEXT NOT NULL, amount REAL NOT NULL, usd_value REAL, ts REAL NOT NULL, tx TEXT
);
CREATE TABLE IF NOT EXISTS pnl (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
  cost_usd REAL NOT NULL DEFAULT 0, reward_usd REAL NOT NULL DEFAULT 0, ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, program TEXT NOT NULL, title TEXT NOT NULL,
  severity TEXT, status TEXT NOT NULL DEFAULT 'candidate', dedup_note TEXT, ts REAL NOT NULL
);
"""


class EngineDB:
    def __init__(self, path: str | Path | None = None) -> None:
        self.postgres_url = os.environ.get("DATABASE_URL", "")
        self.use_postgres = self.postgres_url.startswith(("postgres://", "postgresql://"))
        self.path = Path(path or os.environ.get("GARAP_DB", "garap-engine.sqlite3"))
        self._conn: Any = None
        self._connect()
        self._init_schema()

    def _connect(self) -> None:
        if self.use_postgres:
            try:
                import psycopg  # type: ignore
            except ImportError as exc:
                raise RuntimeError("DATABASE_URL is Postgres but psycopg is not installed; "
                                   "install 'garap-engine[postgres]' or unset DATABASE_URL") from exc
            self._conn = psycopg.connect(self.postgres_url, autocommit=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.path))
            self._conn.row_factory = sqlite3.Row

    def _exec(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        if self.use_postgres:
            sql = sql.replace("?", "%s")
            cur = self._conn.cursor()
            cur.execute(sql, params)
            return cur
        return self._conn.execute(sql, params)

    def _init_schema(self) -> None:
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                self._exec(stmt)
        if not self.use_postgres:
            self._conn.commit()

    def upsert_task(self, task: Any) -> None:
        self._exec(
            "INSERT INTO tasks (id,kind,status,priority,attempts,payload,result,last_error,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,"
            "attempts=excluded.attempts,result=excluded.result,last_error=excluded.last_error,updated_at=excluded.updated_at",
            (task.id, task.kind, task.status.value, task.priority, task.attempts,
             json.dumps(task.payload), json.dumps(task.result, default=str) if task.result is not None else None,
             task.last_error, time.time()),
        )
        if not self.use_postgres:
            self._conn.commit()

    def list_tasks(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self._exec("SELECT * FROM tasks WHERE status=? ORDER BY priority, updated_at", (status,)).fetchall()
        else:
            rows = self._exec("SELECT * FROM tasks ORDER BY priority, updated_at").fetchall()
        return [dict(r) if not isinstance(r, dict) else r for r in rows]

    def save_playbook(self, playbook_id: str, project: str, steps: list[dict[str, Any]]) -> None:
        self._exec(
            "INSERT INTO playbooks (id,project,steps,updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET steps=excluded.steps, updated_at=excluded.updated_at",
            (playbook_id, project, json.dumps(steps), time.time()),
        )
        if not self.use_postgres:
            self._conn.commit()

    def record_claim(self, project: str, wallet: str, asset: str, amount: float,
                     usd_value: float | None = None, tx: str | None = None) -> None:
        self._exec("INSERT INTO claims (project,wallet,asset,amount,usd_value,ts,tx) VALUES (?,?,?,?,?,?,?)",
                   (project, wallet, asset, amount, usd_value, time.time(), tx))
        if not self.use_postgres:
            self._conn.commit()

    def pnl_summary(self) -> dict[str, float]:
        rows = self._exec("SELECT COALESCE(SUM(cost_usd),0) AS c, COALESCE(SUM(reward_usd),0) AS r FROM pnl").fetchall()
        row = rows[0]
        cost = float(row["c"] if isinstance(row, dict) or hasattr(row, "keys") else row[0])
        reward = float(row["r"] if isinstance(row, dict) or hasattr(row, "keys") else row[1])
        return {"cost_usd": cost, "reward_usd": reward, "net_usd": reward - cost}

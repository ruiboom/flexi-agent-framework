"""SQLite persistence for runs and event history.

Coexists in the same SQLite file as the LangGraph AsyncSqliteSaver tables.
Phase 1 keeps things minimal: two tables, raw aiosqlite, no SQLAlchemy.

Postgres swap (when/if we need it): three things change.
  1. ``_connect`` swaps ``aiosqlite.connect`` for an ``asyncpg`` pool acquire.
  2. Parameter binding switches from ``?`` to ``$1`` placeholders in every SQL.
  3. ``PRAGMA journal_mode=WAL`` in ``init_db`` is dropped — Postgres MVCC
     handles concurrency natively.
The function signatures are stable across that swap; callsites won't change.
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    workflow_name TEXT NOT NULL,
    workflow_yaml TEXT NOT NULL,
    inputs_json TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    error TEXT,
    user_id TEXT
);
CREATE INDEX IF NOT EXISTS runs_created_at_idx ON runs(created_at DESC);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(run_id)
);
CREATE INDEX IF NOT EXISTS events_run_seq_idx ON events(run_id, seq);

CREATE TABLE IF NOT EXISTS mcp_servers (
    name TEXT PRIMARY KEY,
    transport TEXT NOT NULL,
    command TEXT,
    args_json TEXT NOT NULL DEFAULT '[]',
    url TEXT,
    env_json TEXT NOT NULL DEFAULT '{}',
    enabled INTEGER NOT NULL DEFAULT 1,
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


@dataclass
class RunRecord:
    run_id: str
    workflow_name: str
    workflow_yaml: str
    inputs: dict[str, Any]
    status: str
    created_at: str
    updated_at: str
    error: str | None = None
    user_id: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@asynccontextmanager
async def _connect(db_path: str | Path) -> AsyncIterator[aiosqlite.Connection]:
    """Single point of contact with the DB driver.

    Replace the body to swap drivers (e.g., asyncpg pool acquire). Callsites
    never construct a connection directly.
    """
    async with aiosqlite.connect(db_path) as db:
        yield db


async def init_db(db_path: str | Path) -> None:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    async with _connect(db_path) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        for stmt in _SCHEMA.strip().split(";\n"):
            stmt = stmt.strip()
            if stmt:
                await db.execute(stmt)
        # Migrations for DBs created before columns were added. SQLite's
        # ALTER TABLE ADD COLUMN is idempotent only via existence checks.
        async with db.execute("PRAGMA table_info(runs)") as cur:
            existing_cols = {row[1] for row in await cur.fetchall()}
        if "user_id" not in existing_cols:
            await db.execute("ALTER TABLE runs ADD COLUMN user_id TEXT")
        await db.commit()


async def save_run(
    db_path: str | Path,
    *,
    run_id: str,
    workflow_name: str,
    workflow_yaml: str,
    inputs: dict[str, Any],
    status: str = "pending",
    user_id: str | None = None,
) -> RunRecord:
    now = _now_iso()
    async with _connect(db_path) as db:
        await db.execute(
            "INSERT INTO runs(run_id, workflow_name, workflow_yaml, inputs_json, status,"
            " created_at, updated_at, user_id) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                workflow_name,
                workflow_yaml,
                json.dumps(inputs),
                status,
                now,
                now,
                user_id,
            ),
        )
        await db.commit()
    return RunRecord(
        run_id=run_id,
        workflow_name=workflow_name,
        workflow_yaml=workflow_yaml,
        inputs=inputs,
        status=status,
        created_at=now,
        updated_at=now,
        user_id=user_id,
    )


async def update_run(
    db_path: str | Path,
    run_id: str,
    *,
    status: str | None = None,
    error: str | None = None,
) -> None:
    fields = ["updated_at = ?"]
    params: list[Any] = [_now_iso()]
    if status is not None:
        fields.append("status = ?")
        params.append(status)
    if error is not None:
        fields.append("error = ?")
        params.append(error)
    params.append(run_id)
    async with _connect(db_path) as db:
        await db.execute(f"UPDATE runs SET {', '.join(fields)} WHERE run_id = ?", params)
        await db.commit()


_RUNS_SELECT = (
    "SELECT run_id, workflow_name, workflow_yaml, inputs_json, status,"
    " created_at, updated_at, error, user_id FROM runs"
)


def _row_to_run(row: Any) -> RunRecord:
    return RunRecord(
        run_id=row[0],
        workflow_name=row[1],
        workflow_yaml=row[2],
        inputs=json.loads(row[3]),
        status=row[4],
        created_at=row[5],
        updated_at=row[6],
        error=row[7],
        user_id=row[8],
    )


async def get_run(db_path: str | Path, run_id: str) -> RunRecord | None:
    async with _connect(db_path) as db:
        async with db.execute(f"{_RUNS_SELECT} WHERE run_id = ?", (run_id,)) as cur:
            row = await cur.fetchone()
    return _row_to_run(row) if row else None


async def list_runs(db_path: str | Path, limit: int = 100) -> list[RunRecord]:
    async with _connect(db_path) as db:
        async with db.execute(
            f"{_RUNS_SELECT} ORDER BY created_at DESC LIMIT ?", (limit,)
        ) as cur:
            rows = await cur.fetchall()
    return [_row_to_run(r) for r in rows]


async def save_event(
    db_path: str | Path,
    *,
    event_id: str,
    run_id: str,
    seq: int,
    kind: str,
    payload: dict[str, Any],
) -> None:
    async with _connect(db_path) as db:
        await db.execute(
            "INSERT INTO events(event_id, run_id, seq, kind, payload_json, created_at)"
            " VALUES(?, ?, ?, ?, ?, ?)",
            (event_id, run_id, seq, kind, json.dumps(payload), _now_iso()),
        )
        await db.commit()


@dataclass
class MCPServerRecord:
    name: str
    transport: str
    command: str | None
    args: list[str]
    url: str | None
    env: dict[str, str]
    enabled: bool
    description: str | None
    created_at: str
    updated_at: str


async def upsert_mcp_server(
    db_path: str | Path,
    *,
    name: str,
    transport: str,
    command: str | None = None,
    args: list[str] | None = None,
    url: str | None = None,
    env: dict[str, str] | None = None,
    enabled: bool = True,
    description: str | None = None,
) -> MCPServerRecord:
    now = _now_iso()
    args = args or []
    env = env or {}
    async with _connect(db_path) as db:
        async with db.execute("SELECT created_at FROM mcp_servers WHERE name = ?", (name,)) as cur:
            row = await cur.fetchone()
        if row:
            await db.execute(
                "UPDATE mcp_servers SET transport=?, command=?, args_json=?, url=?, env_json=?,"
                " enabled=?, description=?, updated_at=? WHERE name=?",
                (
                    transport,
                    command,
                    json.dumps(args),
                    url,
                    json.dumps(env),
                    1 if enabled else 0,
                    description,
                    now,
                    name,
                ),
            )
            created_at = row[0]
        else:
            await db.execute(
                "INSERT INTO mcp_servers(name, transport, command, args_json, url, env_json,"
                " enabled, description, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    name,
                    transport,
                    command,
                    json.dumps(args),
                    url,
                    json.dumps(env),
                    1 if enabled else 0,
                    description,
                    now,
                    now,
                ),
            )
            created_at = now
        await db.commit()
    return MCPServerRecord(
        name=name,
        transport=transport,
        command=command,
        args=args,
        url=url,
        env=env,
        enabled=enabled,
        description=description,
        created_at=created_at,
        updated_at=now,
    )


async def list_mcp_servers(db_path: str | Path) -> list[MCPServerRecord]:
    async with _connect(db_path) as db:
        async with db.execute(
            "SELECT name, transport, command, args_json, url, env_json, enabled, description,"
            " created_at, updated_at FROM mcp_servers ORDER BY name"
        ) as cur:
            rows = await cur.fetchall()
    return [_row_to_mcp(r) for r in rows]


async def get_mcp_server(db_path: str | Path, name: str) -> MCPServerRecord | None:
    async with _connect(db_path) as db:
        async with db.execute(
            "SELECT name, transport, command, args_json, url, env_json, enabled, description,"
            " created_at, updated_at FROM mcp_servers WHERE name=?",
            (name,),
        ) as cur:
            row = await cur.fetchone()
    return _row_to_mcp(row) if row else None


async def delete_mcp_server(db_path: str | Path, name: str) -> bool:
    async with _connect(db_path) as db:
        cur = await db.execute("DELETE FROM mcp_servers WHERE name=?", (name,))
        await db.commit()
        return (cur.rowcount or 0) > 0


def _row_to_mcp(row: Any) -> MCPServerRecord:
    return MCPServerRecord(
        name=row[0],
        transport=row[1],
        command=row[2],
        args=json.loads(row[3]),
        url=row[4],
        env=json.loads(row[5]),
        enabled=bool(row[6]),
        description=row[7],
        created_at=row[8],
        updated_at=row[9],
    )


async def load_events(
    db_path: str | Path,
    run_id: str,
    *,
    after_seq: int = -1,
    limit: int = 10000,
) -> list[dict[str, Any]]:
    async with _connect(db_path) as db:
        async with db.execute(
            "SELECT event_id, run_id, seq, kind, payload_json, created_at"
            " FROM events WHERE run_id = ? AND seq > ? ORDER BY seq ASC LIMIT ?",
            (run_id, after_seq, limit),
        ) as cur:
            rows = await cur.fetchall()
    return [
        {
            "event_id": r[0],
            "run_id": r[1],
            "seq": r[2],
            "kind": r[3],
            "payload": json.loads(r[4]),
            "created_at": r[5],
        }
        for r in rows
    ]
